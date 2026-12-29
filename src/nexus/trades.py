"""Policies that choose which bond trades settle.

`OneByOne` settles each trade as soon as it can go alone. `Together` and `NexusTrades` settle a
batch at once, so that what a participant buys can pay for, or deliver, what it sells.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace

import numpy as np
from ortools.sat.python import cp_model

from contract import Mode, Proposal
from contract.trades import WHOLE, Trade, TradeSnapshot, cost, room
from nexus.optimizer import LARGEST_TOTAL, UNKNOWN_BOUND, WORK_LIMIT, SolverError


class OneByOne:
    """Goes through the queue, oldest first, until a pass settles nothing."""

    policy_id = "one by one"

    def propose(self, snapshot: TradeSnapshot) -> Proposal:
        queue, each = snapshot.queue, cost(snapshot.haircut)
        left = room(snapshot.money, snapshot.bonds, snapshot.haircut).tolist()
        bonds: dict[tuple[int, int], int] = {}
        chosen: list[str] = []

        def pass_through(trades: Sequence[Trade]) -> list[Trade]:
            waiting = []
            for t in trades:
                sold, bought = (t.seller, t.bond), (t.buyer, t.bond)
                for key in (sold, bought):
                    if key not in bonds:
                        bonds[key] = int(snapshot.bonds[key])
                if bonds[sold] < t.amount or left[t.buyer] < each * t.amount:
                    waiting.append(t)
                    continue
                bonds[sold] -= t.amount
                bonds[bought] += t.amount
                left[t.buyer] -= each * t.amount
                left[t.seller] += each * t.amount
                chosen.append(t.trade_id)
            return waiting

        # Older trades could not settle last time, and cannot until a new one does.
        split = len(queue) - snapshot.fresh
        old, new = list(queue[:split]), list(queue[split:])
        waiting = pass_through(new)
        if len(waiting) < len(new):
            queued, count = old + waiting, len(chosen) - 1
            while len(chosen) > count:
                count = len(chosen)
                queued = pass_through(queued)
        return Proposal(snapshot.version, self.policy_id, tuple(chosen), Mode.ORDERED)


class Together:
    """The simple rule, without a solver.

    1. Take the whole queue. While anyone would end short, take the worst shortage, of money or of
       one bond, and drop one trade that adds to it: the smallest that covers the shortage alone,
       or the largest if none does.
    2. Add back the largest dropped trade that fits, until none does.
    """

    policy_id = "together"

    def propose(self, snapshot: TradeSnapshot) -> Proposal:
        kept = by_rule(snapshot)
        ids = tuple(t.trade_id for t, keep in zip(snapshot.queue, kept, strict=True) if keep)
        return Proposal(snapshot.version, self.policy_id, ids, Mode.SIMULTANEOUS)


def by_rule(snapshot: TradeSnapshot) -> list[bool]:
    queue, each = snapshot.queue, cost(snapshot.haircut)
    # Whoever owes more than it could borrow now may do anything that adds nothing to its loan.
    left = np.maximum(room(snapshot.money, snapshot.bonds, snapshot.haircut), 0)
    bonds = snapshot.bonds.copy()
    buys: defaultdict[int, set[int]] = defaultdict(set)
    sells: defaultdict[tuple[int, int], set[int]] = defaultdict(set)

    def move(k: int, sign: int) -> None:
        t = queue[k]
        left[t.buyer] -= sign * each * t.amount
        left[t.seller] += sign * each * t.amount
        bonds[t.buyer, t.bond] += sign * t.amount
        bonds[t.seller, t.bond] -= sign * t.amount

    for k, t in enumerate(queue):
        move(k, 1)
        buys[t.buyer].add(k)
        sells[t.seller, t.bond].add(k)
    dropped = []
    while True:
        poor, bare = int(left.argmin()), divmod(int(bonds.argmin()), bonds.shape[1])
        no_money, no_bonds = int(left[poor]), int(bonds[bare]) * WHOLE
        if min(no_money, no_bonds) >= 0:
            break
        # Holdings were never short at first, so whoever is short has a trade to drop.
        if no_bonds <= no_money:
            blamed, short, unit = sells[bare], -no_bonds, WHOLE
        else:
            blamed, short, unit = buys[poor], -no_money, each
        enough = [k for k in blamed if queue[k].amount * unit >= short]
        k = (
            min(enough, key=lambda k: (queue[k].amount, -k))
            if enough
            else max(blamed, key=lambda k: (queue[k].amount, k))
        )
        move(k, -1)
        buys[queue[k].buyer].remove(k)
        sells[queue[k].seller, queue[k].bond].remove(k)
        dropped.append(k)

    dropped.sort(key=lambda k: (-queue[k].amount, k))
    added = True
    while added:
        added = False
        for k in dropped:
            t = queue[k]
            if bonds[t.seller, t.bond] >= t.amount and left[t.buyer] >= each * t.amount:
                move(k, 1)
                dropped.remove(k)
                added = True
                break
    out = set(dropped)
    return [k not in out for k in range(len(queue))]


class Backup:
    """One by one while there is automatic credit. Without it, batches at regular times."""

    policy_id = "backup"

    def __init__(self, every: int) -> None:
        self.every = every
        self.alone, self.batches = OneByOne(), Together()

    def propose(self, snapshot: TradeSnapshot) -> Proposal:
        if snapshot.haircut is not None:
            found = self.alone.propose(snapshot)
        elif snapshot.time % self.every == 0:
            found = self.batches.propose(snapshot)
        else:
            return Proposal(snapshot.version, self.policy_id, (), Mode.SIMULTANEOUS)
        return replace(found, policy_id=self.policy_id)


class NexusTrades:
    """NEXUS for trades: the batch that settles the most value, then the most value x waiting.

    As in `nexus.optimizer`, the solver only suggests. Its batch is rechecked in integers and taken
    only if it beats the simple rule's. The diagnostics mean the same as there.
    """

    policy_id = "nexus trades"

    def __init__(self, work_limit: float = WORK_LIMIT) -> None:
        self.work_limit = work_limit

    def propose(self, snapshot: TradeSnapshot) -> Proposal:
        queue = snapshot.queue
        amounts = [t.amount for t in queue]
        waits = [t.amount * (snapshot.time - t.agreed_at) for t in queue]
        best, source = by_rule(snapshot), "rule"
        value_bound, waiting_bound, work = sum(amounts), UNKNOWN_BOUND, 0.0
        if all(best):
            source, waiting_bound = "all", sum(waits)
        else:
            value = _total(amounts, best)
            found, bound, proven, used = self._solve(snapshot, amounts, best, 0)
            work += used
            if found and (_total(amounts, found), _total(waits, found)) > (
                value,
                _total(waits, best),
            ):
                best, source = found, "solver"
                value = _total(amounts, best)
            value_bound = value if proven else max(value + 1, min(sum(amounts), round(bound)))
            if proven:
                _require(bound, value)
                found, bound, proven, used = self._solve(snapshot, waits, best, value)
                work += used
                if found and _total(waits, found) > _total(waits, best):
                    best, source = found, "solver"
                waited = _total(waits, best)
                waiting_bound = waited if proven else max(waited + 1, round(bound))
                if proven:
                    _require(bound, waited)
        return Proposal(
            snapshot.version,
            self.policy_id,
            tuple(t.trade_id for t, take in zip(queue, best, strict=True) if take),
            Mode.SIMULTANEOUS,
            (
                ("source", source),
                ("value", _total(amounts, best)),
                ("value_bound", value_bound),
                ("waiting", _total(waits, best)),
                ("waiting_bound", waiting_bound),
                ("work_ms", round(1000 * work)),
            ),
        )

    def _solve(
        self, snapshot: TradeSnapshot, objective: Sequence[int], hint: Sequence[bool], at_least: int
    ) -> tuple[list[bool] | None, float, bool, float]:
        """The batch found, the bound, whether it is proven best, and the work spent."""
        if self.work_limit <= 0 or sum(objective) > LARGEST_TOTAL:
            return None, float(sum(objective)), False, 0.0
        queue, each = snapshot.queue, cost(snapshot.haircut)
        left = np.maximum(room(snapshot.money, snapshot.bonds, snapshot.haircut), 0).tolist()
        model = cp_model.CpModel()
        take = [model.new_bool_var("") for _ in queue]
        money: defaultdict[int, list[tuple[int, int]]] = defaultdict(list)
        bonds: defaultdict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
        for k, t in enumerate(queue):
            money[t.buyer].append((k, -each * t.amount))
            money[t.seller].append((k, each * t.amount))
            bonds[t.buyer, t.bond].append((k, t.amount))
            bonds[t.seller, t.bond].append((k, -t.amount))
        limits = [(terms, left[who]) for who, terms in money.items()]
        limits += [(terms, int(snapshot.bonds[key])) for key, terms in bonds.items()]
        for terms, held in limits:
            if any(weight < 0 for _, weight in terms):
                model.add(
                    cp_model.LinearExpr.weighted_sum(
                        [take[k] for k, _ in terms], [weight for _, weight in terms]
                    )
                    >= -held
                )
        if at_least:
            amounts = [t.amount for t in queue]
            model.add(cp_model.LinearExpr.weighted_sum(take, amounts) >= at_least)
        model.maximize(cp_model.LinearExpr.weighted_sum(take, list(objective)))
        for x, h in zip(take, hint, strict=True):
            model.add_hint(x, h)
        solver = cp_model.CpSolver()
        solver.parameters.num_workers = 1
        solver.parameters.random_seed = 0
        solver.parameters.max_deterministic_time = self.work_limit
        solver.parameters.linearization_level = 2
        status = solver.status_name(solver.solve(model))
        if status not in ("OPTIMAL", "FEASIBLE", "UNKNOWN"):
            raise SolverError(f"the solver answered {status}")
        work = float(solver.response_proto.deterministic_time)
        if status == "UNKNOWN":
            return None, float(sum(objective)), False, work
        found = [bool(solver.value(x)) for x in take]
        if not payable(snapshot, found):
            raise SolverError("the solver returned a batch that leaves someone short")
        return found, solver.best_objective_bound, status == "OPTIMAL", work


def payable(snapshot: TradeSnapshot, chosen: Sequence[bool]) -> bool:
    money, bonds = snapshot.money.copy(), snapshot.bonds.copy()
    for t, take in zip(snapshot.queue, chosen, strict=True):
        if take:
            money[t.buyer] -= t.amount
            money[t.seller] += t.amount
            bonds[t.buyer, t.bond] += t.amount
            bonds[t.seller, t.bond] -= t.amount
    before = np.minimum(room(snapshot.money, snapshot.bonds, snapshot.haircut), 0)
    after = room(money, bonds, snapshot.haircut)
    enough: bool = bonds.min() >= 0 and np.min(after - before) >= 0
    return bool(enough)


def _total(weights: Sequence[int], chosen: Sequence[bool]) -> int:
    return sum(w for w, take in zip(weights, chosen, strict=True) if take)


def _require(bound: float, reached: int) -> None:
    """A proven bound must not be below what is known to be possible."""
    if bound < reached * (1 - 1e-12) - 0.5:
        raise SolverError("the solver called a batch optimal that a known batch beats")
