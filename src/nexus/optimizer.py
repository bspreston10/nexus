"""NEXUS: choose the batch that settles the most value, then the value that has waited longest.

The solver only suggests. Its batch is rechecked here in integers and submitted only if it beats
LSM+, so a solve that runs out of work costs nothing but time. An answer that cannot be right raises
`SolverError` instead: falling back would hide a defect that puts every other proof in doubt.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ortools.sat.python import cp_model

from contract import Mode, Proposal, Snapshot
from nexus.lsm import LsmPlus

# Work units the solver may spend on each stage. They count operations, not time, so the same
# queue always stops at the same point. One unit is roughly a second. See docs/DECISIONS.md, D-18.
WORK_LIMIT = 5.0

# Coefficients must fit in the solver's 64-bit integers with room to add them up.
LARGEST_TOTAL = 2**62

UNKNOWN_BOUND = -1


class SolverError(Exception):
    """The solver contradicted something already known to be true."""


@dataclass(frozen=True, slots=True)
class Solve:
    """`chosen` is None if the solver found nothing. `proven` means its gap closed completely."""

    chosen: tuple[bool, ...] | None
    bound: float
    proven: bool
    work: float


class Nexus:
    """Diagnostics, all integers unless noted:

    - `source`: "all" (the whole queue is payable), "solver" or "lsm+" (the fallback)
    - `value`, `value_bound`: value settled and the most any batch could settle. They are equal
      only when the submitted batch is proven to settle the most possible.
    - `waiting`, `waiting_bound`: the same for value x seconds waited, among batches of that value.
      The bound is -1 if this stage was not run.
    - `lsm_plus_value`: what LSM+ would have settled from this snapshot
    - `work_ms`: thousandths of a work unit spent
    """

    policy_id = "nexus"

    def __init__(self, work_limit: float = WORK_LIMIT) -> None:
        self.work_limit = work_limit

    def propose(self, snapshot: Snapshot) -> Proposal:
        queue = snapshot.queue
        amounts = [p.amount for p in queue]
        waits = [p.amount * (snapshot.time - p.released_at) for p in queue]

        by_rule = set(LsmPlus().propose(snapshot).payment_ids)
        fallback = tuple(p.payment_id in by_rule for p in queue)
        fallback_value = _total(amounts, fallback)
        best, source = fallback, "lsm+"
        value_bound, waiting_bound, work = sum(amounts), UNKNOWN_BOUND, 0.0

        if all(fallback):
            source, waiting_bound = "all", sum(waits)
        else:
            first = self._solve(snapshot, amounts, hint=fallback)
            work += first.work
            best, source = self._better(snapshot, first.chosen, best, source)
            value = _total(amounts, best)
            if first.proven:
                _require_best(first, amounts, value)
                value_bound = value
                second = self._solve(snapshot, waits, hint=best, at_least=value)
                work += second.work
                best, source = self._better(snapshot, second.chosen, best, source)
                waiting = _total(waits, best)
                if second.proven:
                    _require_best(second, waits, waiting)
                    waiting_bound = waiting
                elif second.work:
                    waiting_bound = _open_bound(second.bound, waiting, sum(waits))
            else:
                value_bound = _open_bound(first.bound, value, sum(amounts))

        return Proposal(
            snapshot.version,
            self.policy_id,
            tuple(p.payment_id for p, take in zip(queue, best, strict=True) if take),
            Mode.SIMULTANEOUS,
            (
                ("source", source),
                ("value", _total(amounts, best)),
                ("value_bound", value_bound),
                ("waiting", _total(waits, best)),
                ("waiting_bound", waiting_bound),
                ("lsm_plus_value", fallback_value),
                ("work_ms", round(1000 * work)),
            ),
        )

    def _better(
        self,
        snapshot: Snapshot,
        new: tuple[bool, ...] | None,
        old: tuple[bool, ...],
        old_source: str,
    ) -> tuple[tuple[bool, ...], str]:
        """Take `new` only if it is ahead on value, or level on value and ahead on waiting."""
        if new is None:
            return old, old_source
        if not _payable(snapshot, new):
            raise SolverError("the solver returned a batch that overdraws a bank")
        if _score(snapshot, new) <= _score(snapshot, old):
            return old, old_source
        return new, "solver"

    def _solve(
        self,
        snapshot: Snapshot,
        objective: Sequence[int],
        *,
        hint: Sequence[bool],
        at_least: int = 0,
    ) -> Solve:
        """Maximize `objective` over payable batches that settle `at_least` this much value."""
        if self.work_limit <= 0 or sum(objective) > LARGEST_TOTAL:
            return Solve(None, float("inf"), proven=False, work=0.0)
        queue = snapshot.queue
        model = cp_model.CpModel()
        take = [model.new_bool_var("") for _ in queue]
        for i, reserves in enumerate(snapshot.reserves):
            outflow = sum(p.amount * x for p, x in zip(queue, take, strict=True) if p.sender == i)
            inflow = sum(p.amount * x for p, x in zip(queue, take, strict=True) if p.receiver == i)
            model.add(outflow - inflow <= reserves)
        if at_least:
            amounts = [p.amount for p in queue]
            model.add(cp_model.LinearExpr.weighted_sum(take, amounts) >= at_least)
        model.maximize(cp_model.LinearExpr.weighted_sum(take, list(objective)))
        for x, h in zip(take, hint, strict=True):
            model.add_hint(x, h)

        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = 0
        solver.parameters.max_deterministic_time = self.work_limit
        # Full linear relaxation. Without it, queues of 200 payments stay about 20% from proven.
        solver.parameters.linearization_level = 2
        status = solver.status_name(solver.solve(model))
        if status not in ("OPTIMAL", "FEASIBLE", "UNKNOWN"):
            # LSM+ already supplied a valid batch, so "infeasible" cannot be true.
            raise SolverError(f"the solver answered {status}")
        found = status != "UNKNOWN"
        return Solve(
            tuple(bool(solver.value(x)) for x in take) if found else None,
            # With no batch found, the solver's bound is a placeholder 0, not a bound.
            solver.best_objective_bound if found else float("inf"),
            proven=status == "OPTIMAL",
            work=solver.response_proto.deterministic_time,
        )


def _total(weights: Sequence[int], chosen: Sequence[bool]) -> int:
    return sum(w for w, take in zip(weights, chosen, strict=True) if take)


def _score(snapshot: Snapshot, chosen: Sequence[bool]) -> tuple[int, int]:
    taken = [p for p, take in zip(snapshot.queue, chosen, strict=True) if take]
    value = sum(p.amount for p in taken)
    return value, sum(p.amount * (snapshot.time - p.released_at) for p in taken)


def _require_best(solve: Solve, weights: Sequence[int], best: int) -> None:
    if solve.chosen is None or _total(weights, solve.chosen) < best:
        raise SolverError("the solver called a batch optimal that a known batch beats")


def _payable(snapshot: Snapshot, chosen: Sequence[bool]) -> bool:
    balances = list(snapshot.reserves)
    for p, take in zip(snapshot.queue, chosen, strict=True):
        if take:
            balances[p.sender] -= p.amount
            balances[p.receiver] += p.amount
    return min(balances) >= 0


def _open_bound(bound: float, reached: int, ceiling: int) -> int:
    """An integer bound for an unproven stage, always above `reached` so it never looks proven."""
    if bound >= ceiling:
        return ceiling
    if bound >= 2**53:  # floats skip integers up here, so step up to stay on the safe side
        bound = math.nextafter(bound, math.inf)
    return max(reached + 1, round(bound))
