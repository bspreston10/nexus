"""Banks that hold payments back. The plan is docs/PLAN_HOLD_BACK.md.

Each payment has an urgency. A bank may hold back its least urgent payments and send them when the
last hour begins. Its cost for a day is

    own outgoing payments x urgency x time waited since they arrived

Waiting counts from arrival, not from sending, so holding a payment back never hides its delay.
Banks of similar size make the same choice.
"""

import math
import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np

from contract import Obligation
from gaia.economy import STREAMS, draw_day
from gaia.engine import run_day
from gaia.journal import Kind, Record, fingerprint
from study import reaction, runner
from study.reaction import (
    GROUPS,
    Lab,
    Outcome,
    Profile,
    Savings,
    base,
    expected_value,
    mover,
    moves,
)

PLAN = runner.ROOT / "scenarios" / "holding.toml"
SHARES = (0, 10, 25, 50, 75)  # percentage of its payments, least urgent first, that a bank holds
SCALE = 1000  # urgency is a whole number from 0 to 999, so that costs add up exactly
LAST_HOUR = 3600
TOLERANCE = 0.03  # a saving this small does not unsettle anyone
NEGLIGIBLE = 0.015  # the search ignores savings below this


@dataclass(frozen=True, slots=True)
class Cell:
    """One day under one policy, with a share held back for every bank."""

    policy: str
    seed: int
    day: int
    shares: tuple[int, ...]

    @property
    def key(self) -> str:
        return f"{self.policy}|{self.seed}|{self.day}|{','.join(map(str, self.shares))}"


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


def draw_urgency(seed: int, day: int, count: int) -> list[int]:
    """One for each payment, evenly spread. It has its own stream, so the day stays as it was."""
    stream = np.random.SeedSequence(seed, spawn_key=(day, len(STREAMS)))
    return [int(u) for u in np.random.default_rng(stream).integers(0, SCALE, size=count)]


def hold_back(
    obligations: Sequence[Obligation],
    urgency: Mapping[str, int],
    shares: Sequence[int],
    until: int,
) -> list[Obligation]:
    """The same payments, with those held back sent at `until`, or on arrival if that is later."""
    return [
        replace(o, release_at=max(o.release_at, until))
        if 100 * urgency[o.payment_id] < shares[o.sender] * SCALE
        else o
        for o in obligations
    ]


@dataclass(frozen=True, slots=True)
class Totals:
    """By sending bank, in value x seconds. `waited` and `possible` are weighted by urgency."""

    waited: list[int]
    possible: list[int]  # what `waited` would be if nothing settled
    plain_waited: list[int]
    plain_possible: list[int]
    unpaid: list[int]  # value


def bank_totals(
    journal: Sequence[Record], urgency: Mapping[str, int], banks: int, cutoff: int
) -> Totals:
    arrived: dict[str, Obligation] = {}
    settled: dict[str, int] = {}
    for record in journal:
        if record.obligation is not None:
            arrived[record.obligation.payment_id] = record.obligation
        if record.kind is Kind.SETTLEMENT:
            settled.update((payment_id, record.time) for payment_id, _ in record.transitions)
    t = Totals(*([0] * banks for _ in range(5)))
    for payment_id, o in arrived.items():
        waited = o.amount * (settled.get(payment_id, cutoff) - o.recognized_at)
        possible = o.amount * (cutoff - o.recognized_at)
        t.waited[o.sender] += urgency[payment_id] * waited
        t.possible[o.sender] += urgency[payment_id] * possible
        t.plain_waited[o.sender] += waited
        t.plain_possible[o.sender] += possible
        if payment_id not in settled:
            t.unpaid[o.sender] += o.amount
    return t


def delay(waited: Sequence[int], possible: Sequence[int]) -> float:
    """From 0, everything instant, to 1, nothing settled."""
    return sum(waited) / sum(possible)


def tail(waited: Sequence[int], possible: Sequence[int]) -> float:
    """Mean delay of the worst tenth of the banks that had something to send."""
    by_bank = sorted(w / p for w, p in zip(waited, possible, strict=True) if p)
    worst = by_bank[-math.ceil(len(waited) / 10) :]
    return sum(worst) / len(worst)


def run_cell(cell: Cell) -> dict[str, Any]:
    s = replace(base(), seed=cell.seed)
    day = draw_day(s, cell.day)
    drawn = draw_urgency(cell.seed, cell.day, len(day.obligations))
    urgency = {o.payment_id: u for o, u in zip(day.obligations, drawn, strict=True)}
    sent = hold_back(day.obligations, urgency, cell.shares, s.day_seconds - LAST_HOUR)
    make, _ = runner.POLICIES[cell.policy]
    policy = runner.Timed(make())
    run = run_day(
        day.opening, sent, s.decision_times, s.day_seconds, policy, audit_every_step=False
    )
    if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
        raise RuntimeError(f"the ledger rejected something: {cell.key}")
    journal = run.ledger.journal
    t = bank_totals(journal, urgency, s.banks, s.day_seconds)
    counts = runner.solver_counts(run)
    return {
        "key": cell.key,
        "waited": t.waited,
        "unpaid": t.unpaid,
        "delay": delay(t.waited, t.possible),
        "bank_tail": tail(t.waited, t.possible),
        "plain_delay": delay(t.plain_waited, t.plain_possible),
        "due": sum(o.amount for o in day.obligations),
        "decisions": counts["decisions"],
        "proven": counts["proven"],
        "inputs": day.fingerprint,
        "journal": fingerprint(journal),
        "seconds": sum(policy.microseconds) / 1e6,
    }


def source_hash() -> str:
    """The code behind the reserve study, which this one uses, plus this file."""
    return reaction.source_hash() + runner.file_hash(Path(__file__))


def holding_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())


def cells_at(policy: str, seed: int, day: int, profile: Profile) -> list[Cell]:
    """The day with everyone at their group's share, then with one bank making each move."""
    shares = [SHARES[k] for k, group in zip(profile, GROUPS, strict=True) for _ in group]
    cells = [Cell(policy, seed, day, tuple(shares))]
    for m in moves(profile, len(SHARES)):
        moved = list(shares)
        moved[mover(m.group, day)] = SHARES[profile[m.group] + m.step]
        cells.append(Cell(policy, seed, day, tuple(moved)))
    return cells


def savings(by_day: Mapping[int, Sequence[Mapping[str, Any]]], profile: Profile) -> Savings:
    """What a bank saves on average by moving alone, as a share of its cost.

    `by_day` holds each day's rows in the order of `cells_at`. Costs are divided by what the bank
    expects to send, so banks of different sizes in a group count equally.
    """
    size = expected_value(base())
    found: list[dict[int, float]] = [{} for _ in profile]
    for n, m in enumerate(moves(profile, len(SHARES)), 1):
        stay = moved = 0.0
        for day, rows in by_day.items():
            bank = mover(m.group, day)
            stay += rows[0]["waited"][bank] / size[bank]
            moved += rows[n]["waited"][bank] / size[bank]
        found[m.group][m.step] = 1 - moved / stay
    return found


class Search:
    """Finds settled choices on the development days."""

    def __init__(self, lab: Lab) -> None:
        self.lab = lab
        self.plan = plan()["search"]

    def savings(self, policy: str, profile: Profile, days: Sequence[int]) -> Savings:
        by_day = {d: cells_at(policy, self.plan["seed"], d, profile) for d in days}
        self.lab.run(c for cells in by_day.values() for c in cells)
        return savings({d: self.lab.run(cells) for d, cells in by_day.items()}, profile)

    def days(self, policy: str) -> range:
        first = self.plan["first_day"]
        return range(first, first + self.plan["days"][policy])

    def settle(self, policy: str, start: int) -> Outcome:
        """Get close on the first few days, then settle on all of them."""

        def on(days: Sequence[int]) -> Callable[[Profile], Savings]:
            return lambda p: self.savings(policy, p, days)

        days = self.days(policy)
        limits = TOLERANCE, NEGLIGIBLE
        begin = (start,) * len(GROUPS)
        look = reaction.settle(on(days[: self.plan["first_look"]]), begin, *limits)
        return reaction.settle(on(days), look.profile or look.path[-1], *limits)
