"""Banks that choose their own reserves. The plan is docs/PLAN_BANK_REACTION.md.

A bank's cost for a day, in unit-days (one minor unit held or waiting for one whole day):

    price x opening reserves + own outgoing payments x time waited

Banks of similar size choose the same reserve level. Levels are settled when no single bank could
save more than `TOLERANCE` of its own cost by moving one level alone.
"""

import json
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from multiprocessing import get_context
from pathlib import Path
from typing import Any, Self

import numpy as np

from contract import Obligation
from gaia.economy import Day, draw_day, split
from gaia.engine import run_day
from gaia.journal import Kind, Record, fingerprint
from gaia.scenario import Scenario
from study import runner
from study.metrics import measure

# Reserves as a percentage of the value a bank expects to send in a day.
LEVELS = (0, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12, 16)
REACTION = runner.ROOT / "scenarios" / "reaction.toml"
GROUPS = (range(0, 3), range(3, 8), range(8, 20))  # bank 0 is the largest
TOLERANCE = 0.01  # a saving this small does not unsettle anyone
NEGLIGIBLE = 0.005  # the search ignores savings below this, which are mostly noise

type Profile = tuple[int, ...]  # each group's position in LEVELS
type Savings = Sequence[Mapping[int, float]]  # by group: move (-1 or +1) -> share of cost saved


@dataclass(frozen=True, slots=True)
class Cell:
    """One day under one policy, with a reserve level for every bank."""

    policy: str
    seed: int
    day: int
    levels: tuple[float, ...]

    @property
    def key(self) -> str:
        return f"{self.policy}|{self.seed}|{self.day}|{','.join(f'{x:g}' for x in self.levels)}"


def base() -> Scenario:
    return runner.scenarios(runner.ROOT / "scenarios" / "study.toml")["base"]


def expected_value(s: Scenario) -> np.ndarray:
    """What each bank expects to send in a day, before that day's shock."""
    sizes = np.arange(1, s.banks + 1, dtype=float) ** -s.size_exponent
    value: np.ndarray = s.mean_payments * s.mean_amount * sizes / sizes.sum()
    return value


def with_reserves(day: Day, s: Scenario, levels: Sequence[float]) -> Day:
    """The same day with other opening reserves. The payments do not change."""
    wanted = np.array(levels) * expected_value(s) / 100
    total = round(float(wanted.sum()))
    reserves = tuple(split(total, wanted.tolist())) if total else (0,) * s.banks
    return replace(day, opening=replace(day.opening, reserves=reserves))


def bank_totals(
    journal: Sequence[Record], banks: int, cutoff: int
) -> tuple[list[int], list[int], list[int]]:
    """By sending bank: value x seconds waited, value unpaid at cutoff, value due."""
    known: dict[str, Obligation] = {}
    since: dict[str, int] = {}
    waited, unpaid, due = [0] * banks, [0] * banks, [0] * banks
    for record in journal:
        if record.obligation is not None:
            known[record.obligation.payment_id] = record.obligation
        for payment_id, _ in record.transitions:
            o = known[payment_id]
            if record.kind is Kind.RELEASE:
                since[payment_id] = record.time
                due[o.sender] += o.amount
            elif record.kind is Kind.SETTLEMENT:
                waited[o.sender] += o.amount * (record.time - since.pop(payment_id))
    for payment_id, start in since.items():
        o = known[payment_id]
        waited[o.sender] += o.amount * (cutoff - start)
        unpaid[o.sender] += o.amount
    return waited, unpaid, due


def run_cell(cell: Cell) -> dict[str, Any]:
    s = replace(base(), seed=cell.seed)
    day = with_reserves(draw_day(s, cell.day), s, cell.levels)
    make, _ = runner.POLICIES[cell.policy]
    policy = runner.Timed(make())
    run = run_day(
        day.opening,
        day.obligations,
        s.decision_times,
        s.day_seconds,
        policy,
        audit_every_step=False,
    )
    if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
        raise RuntimeError(f"the ledger rejected something: {cell.key}")
    journal = run.ledger.journal
    waited, unpaid, due = bank_totals(journal, s.banks, s.day_seconds)
    m = measure(journal, day.opening.reserves, s.day_seconds)
    counts = runner.solver_counts(run)
    return {
        "key": cell.key,
        "held": list(day.opening.reserves),
        "waited": waited,
        "unpaid": unpaid,
        "due": due,
        "delay": m.delay,
        "bank_tail": m.bank_tail,
        "passed_max": m.passed_max,
        "decisions": counts["decisions"],
        "proven": counts["proven"],
        "inputs": day.fingerprint,
        "journal": fingerprint(journal),
        "seconds": sum(policy.microseconds) / 1e6,
    }


def costs(row: Mapping[str, Any], price: float, day_seconds: int, unpaid: float = 0) -> np.ndarray:
    """Each bank's cost in unit-days. `unpaid` adds that many days for a payment left at cutoff."""
    held, waited, left = (np.array(row[k], float) for k in ("held", "waited", "unpaid"))
    total: np.ndarray = price * held + waited / day_seconds + unpaid * left
    return total


class Lab:
    """Runs cells in parallel and keeps every result, so nothing is run twice."""

    def __init__(
        self,
        folder: Path,
        processes: int,
        run_one: Callable[[Any], dict[str, Any]] | None = None,
        source: str = "",
    ) -> None:
        """Runs reserve cells unless given another `run_one`, with the hash of its own code."""
        self.run_one = run_one or run_cell
        folder.mkdir(parents=True, exist_ok=True)
        plan = {"source": source or source_hash(), "environment": runner.environment()}
        plan_file = folder / "plan.json"
        if not plan_file.exists():
            plan_file.write_text(json.dumps(plan))
        elif json.loads(plan_file.read_text()) != plan:
            raise SystemExit(f"{folder} was made by different code or packages.")
        self.file = folder / "cells.jsonl"
        self.done: dict[str, dict[str, Any]] = {}
        if self.file.exists():
            text = self.file.read_text()
            whole = text[: text.rfind("\n") + 1]  # an interrupted write leaves half a line
            self.file.write_text(whole)
            self.done = {row["key"]: row for row in map(json.loads, whole.splitlines())}
        self.pool = get_context("spawn").Pool(processes)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.pool.terminate()

    def run(self, cells: Iterable[Any]) -> list[dict[str, Any]]:
        cells = list(cells)
        todo = list(dict.fromkeys(c for c in cells if c.key not in self.done))
        with self.file.open("a") as out:
            for row in self.pool.imap_unordered(self.run_one, todo):
                out.write(json.dumps(row) + "\n")
                out.flush()
                self.done[row["key"]] = row
        return [self.done[c.key] for c in cells]


def source_hash() -> str:
    """The runner's own hash, plus this file."""
    return runner.source_hash() + runner.file_hash(Path(__file__))


def bank_levels(profile: Profile) -> tuple[float, ...]:
    return tuple(LEVELS[k] for k, group in zip(profile, GROUPS, strict=True) for _ in group)


@dataclass(frozen=True, slots=True)
class Move:
    group: int
    step: int


def moves(profile: Profile, choices: int = len(LEVELS)) -> list[Move]:
    """Every one-level move open to a single bank of each group."""
    return [
        Move(g, step) for g, k in enumerate(profile) for step in (-1, 1) if 0 <= k + step < choices
    ]


def mover(group: int, day: int) -> int:
    """The bank of this group that makes the move on this day. They take turns."""
    return GROUPS[group][day % len(GROUPS[group])]


def cells_at(policy: str, seed: int, day: int, profile: Profile) -> list[Cell]:
    """The day with everyone at their group's level, then with one bank making each move."""
    levels = bank_levels(profile)
    cells = [Cell(policy, seed, day, levels)]
    for m in moves(profile):
        bank, moved = mover(m.group, day), list(levels)
        moved[bank] = LEVELS[profile[m.group] + m.step]
        cells.append(Cell(policy, seed, day, tuple(moved)))
    return cells


def savings(
    by_day: Mapping[int, Sequence[Mapping[str, Any]]],
    profile: Profile,
    price: float,
    unpaid: float = 0,
) -> list[dict[int, float]]:
    """What a bank saves on average by moving alone, as a share of its cost.

    `by_day` holds each day's rows in the order of `cells_at`. Costs are divided by what the bank
    expects to send, so banks of different sizes in a group count equally.
    """
    s = base()
    size = expected_value(s)
    found: list[dict[int, float]] = [{} for _ in profile]
    for n, m in enumerate(moves(profile), 1):
        stay = moved = 0.0
        for day, rows in by_day.items():
            bank = mover(m.group, day)
            stay += costs(rows[0], price, s.day_seconds, unpaid)[bank] / size[bank]
            moved += costs(rows[n], price, s.day_seconds, unpaid)[bank] / size[bank]
        found[m.group][m.step] = 1 - moved / stay
    return found


@dataclass(frozen=True, slots=True)
class Outcome:
    """`profile` is None if the search went in circles without passing a settled one."""

    profile: Profile | None
    path: tuple[Profile, ...]


def settle(
    savings_at: Callable[[Profile], Savings],
    start: Profile,
    tolerance: float = TOLERANCE,
    negligible: float = NEGLIGIBLE,
) -> Outcome:
    """Let every group move to the neighbouring level its banks prefer until none wants to.

    If the groups start going round in circles, only the one with the most to gain moves. If that
    goes in circles too, the most settled profile seen is used, provided it is within `tolerance`.
    """
    unrest: dict[Profile, float] = {}
    profile, together = start, True
    while True:
        best = [max(options.items(), key=lambda x: x[1]) for options in savings_at(profile)]
        unrest[profile] = max(saved for _, saved in best)
        if unrest[profile] <= negligible:
            return Outcome(profile, tuple(unrest))
        keen = [g for g, (_, saved) in enumerate(best) if saved > negligible]
        alone = max(keen, key=lambda g: best[g][1])
        following = _move(profile, best, keen if together else [alone])
        if together and following in unrest:
            together = False
            following = _move(profile, best, [alone])
        if following in unrest:
            calmest = min(unrest, key=lambda p: unrest[p])
            settled = unrest[calmest] <= tolerance
            return Outcome(calmest if settled else None, tuple(unrest))
        profile = following


def _move(profile: Profile, best: Sequence[tuple[int, float]], groups: Iterable[int]) -> Profile:
    moved = list(profile)
    for g in groups:
        moved[g] += best[g][0]
    return tuple(moved)


def reserve_share(profile: Profile) -> float:
    """Total reserves as a percentage of expected daily value."""
    size = expected_value(base())
    return float(np.array(bank_levels(profile)) @ size / size.sum())


def plan() -> dict[str, Any]:
    return tomllib.loads(REACTION.read_text())


class Search:
    """Finds settled levels on the development days."""

    def __init__(self, lab: Lab) -> None:
        self.lab = lab
        self.plan = plan()["search"]
        first = self.plan["first_day"]
        self.days = range(first, first + self.plan["days"])

    def rows(self, policy: str, profile: Profile, days: Sequence[int]) -> dict[int, list[Any]]:
        by_day = {d: cells_at(policy, self.plan["seed"], d, profile) for d in days}
        self.lab.run(c for cells in by_day.values() for c in cells)
        return {d: self.lab.run(cells) for d, cells in by_day.items()}

    def settle(self, policy: str, start: int, price: float, unpaid: float = 0) -> Outcome:
        """Get close on the first few days, then settle on all of them."""

        def on(days: Sequence[int]) -> Callable[[Profile], Savings]:
            return lambda p: savings(self.rows(policy, p, days), p, price, unpaid)

        look = settle(on(self.days[: self.plan["first_look"]]), (start,) * len(GROUPS))
        return settle(on(self.days), look.profile or look.path[-1])

    def share(self, policy: str, price: float) -> float:
        """Settled reserves as a percentage of daily value, averaged over both starts."""
        found = [self.settle(policy, k, price).profile for k in self.plan["starts"]]
        if None in found:
            raise SystemExit(f"{policy} does not settle at price {price}")
        return sum(reserve_share(p) for p in found if p) / len(found)
