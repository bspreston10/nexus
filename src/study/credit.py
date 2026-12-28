"""Days with intraday credit, what was borrowed, and the least that would have done.

The plan is docs/PLAN_CREDIT.md. Days come from `study.limits`, and loans from `gaia.credit`.
"""

import tomllib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from gaia.credit import Credit
from gaia.economy import Day
from gaia.engine import run_day
from gaia.journal import Kind, Record, fingerprint
from study import limits, runner
from study.chaps import waiting
from study.limits import MILLION, Flows, flows, make, split_day, threshold
from study.metrics import measure
from study.reaction import Lab

PLAN = runner.ROOT / "scenarios" / "credit.toml"
HOUR = 3600
SOURCES = ("central bank", "banks")
DESCRIBE = "describe"  # in place of a policy, for measures of the day itself


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


# What was borrowed


@dataclass(frozen=True, slots=True)
class Borrowing:
    loans: int  # payments made with borrowed money
    lent: int  # over the day. Money lent twice counts twice
    peak: int  # most owed at once by all banks
    in_use: int  # amount owed x seconds, up to the cutoff
    unpaid: int  # owed at the cutoff
    unpaid_banks: int
    exposure: int  # most owed at once by one bank to one lender


def borrowing(journal: Sequence[Record], cutoff: int) -> Borrowing:
    """Read from the journal alone."""
    owed: defaultdict[tuple[str, str], int] = defaultdict(int)
    loans = lent = peak = in_use = exposure = total = last = 0
    for record in journal:
        if record.kind not in (Kind.LOAN, Kind.REPAYMENT):
            continue
        in_use += total * (record.time - last)
        last = record.time
        for account, amount in record.lines:
            if account.name in ("central_bank_borrowing", "interbank_borrowing"):
                owed[account.entity, account.counterparty] -= amount
                total -= amount
                lent += max(0, -amount)
        loans += record.kind is Kind.LOAN
        peak, exposure = max(peak, total), max(exposure, *owed.values())
    in_use += total * (cutoff - last)
    left = {borrower for (borrower, _), amount in owed.items() if amount}
    return Borrowing(loans, lent, peak, in_use, total, len(left), exposure)


# The least credit that gives the same delay


def least_credit(f: Flows, most: np.ndarray, saved: float) -> tuple[float, float]:
    """The least credit in use, in millions x seconds, that saves `saved` millions x seconds of
    waiting: a proven lower limit, and what the solver reached.

    Payments may be split at will and every one is known in advance. `most` is each bank's limit.
    """
    steps, pairs, banks = len(f.seconds), len(f.pairs), len(f.reserves)
    paid = np.arange(steps * pairs).reshape(steps, pairs)
    owed = paid.size + np.arange(steps * banks)
    sender, receiver = np.array(f.pairs).T
    decision = np.repeat(np.arange(steps), pairs)
    # One row per bank and decision, one per pair and decision after the first, and one for waiting.
    first, later = steps * banks, np.arange((steps - 1) * pairs)
    rows = [decision * banks + np.tile(sender, steps), decision * banks + np.tile(receiver, steps)]
    rows += [np.arange(first), first + later, first + later]
    rows += [np.full(paid.size, first + later.size)]
    cols = [paid.ravel(), paid.ravel(), owed, paid[:-1].ravel(), paid[1:].ravel(), paid.ravel()]
    weight = np.repeat(f.seconds, pairs)
    scale = float(f.seconds.max())  # keeps the numbers in the last row near one
    values = [np.ones(paid.size), -np.ones(paid.size), -np.ones(first)]
    values += [np.ones(later.size), -np.ones(later.size), -weight / scale]
    bounds = np.concatenate([np.tile(f.reserves, steps), np.zeros(later.size), [-saved / scale]])
    cost = np.concatenate([np.zeros(paid.size), -np.repeat(f.seconds, banks)])
    upper = np.concatenate([f.due.ravel(), np.tile(most, steps)])
    entries = np.concatenate(rows), np.concatenate(cols), np.concatenate(values)
    _, prices, total = limits.maximize(cost, upper, bounds, entries, "ipm")
    short = prices[:first].reshape(steps, banks)
    back = prices[first : first + later.size].reshape(steps - 1, pairs)
    return certified_credit(f, most, saved, short, back, float(prices[-1]) / scale), -total


def certified_credit(
    f: Flows, most: np.ndarray, saved: float, short: np.ndarray, back: np.ndarray, worth: float
) -> float:
    """A limit that holds whatever non-negative prices are given (weak duality).

    `short[k, b]` prices bank b's money after decision k, `back[k, p]` prices pair p's total falling
    after decision k, and `worth` is the credit that a unit of waiting saved is worth.
    """
    short, back, worth = np.maximum(short, 0.0), np.maximum(back, 0.0), max(worth, 0.0)
    sender, receiver = np.array(f.pairs).T
    none = np.zeros((1, len(f.pairs)))
    per_paid = short[:, sender] - short[:, receiver] - worth * f.seconds[:, None]
    per_paid += np.vstack([back, none]) - np.vstack([none, back])
    per_owed = f.seconds[:, None] - short
    return float(
        worth * saved
        - (short @ f.reserves).sum()
        + (f.due * np.minimum(per_paid, 0.0)).sum()
        + (np.minimum(per_owed, 0.0) @ most).sum()
    )


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day under one policy and one borrowing limit. With `least`, also the least credit that
    would give the same delay.
    """

    kind: str  # "simple" or "chaps"
    seed: int
    day: int
    policy: str
    limit: float = 0.0  # as a share of each bank's opening reserves
    source: str = ""  # who lends, if anyone does
    split: int = 0
    hours: int = 1  # before the cutoff, when the last loan may be made
    least: bool = False

    @property
    def key(self) -> str:
        what = f"{self.policy}|{self.limit}|{self.source}|{self.split}|{self.hours}|{self.least}"
        return f"{self.kind}|{self.seed}|{self.day}|{what}"


def credit_for(cell: Cell, day: Day, cutoff: int) -> Credit | None:
    if (cell.limit > 0) != (cell.source in SOURCES):
        raise ValueError(f"a limit needs a lender, and a lender a limit: {cell.key}")
    if not cell.limit:
        return None
    most = tuple(round(cell.limit * r) for r in day.opening.reserves)
    return Credit(most, cutoff - cell.hours * HOUR, cell.source == "banks")


def run_cell(cell: Cell) -> dict[str, Any]:
    made = make(cell.kind, cell.seed, cell.day)
    if cell.policy == DESCRIBE:
        label = {"key": cell.key, "kind": cell.kind, "day": cell.day}
        return label | limits.describe(made) | {"inputs": made.day.fingerprint}
    inputs, day, cutoff = made.day.fingerprint, made.day, made.cutoff
    if cell.split:
        day = split_day(day, threshold(made, cell.split))
    credit = credit_for(cell, day, cutoff)
    policy = runner.Timed(runner.POLICIES[cell.policy][0]())
    run = run_day(day.opening, day.obligations, made.times, cutoff, policy, credit=credit,
                  audit_every_step=False)  # fmt: skip
    if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
        raise RuntimeError(f"the ledger rejected something: {cell.key}")
    journal, reserves = run.ledger.journal, day.opening.reserves
    result = asdict(measure(journal, reserves, cutoff))
    del result["drawn"]  # it follows payments only, and loans move money too
    used = borrowing(journal, cutoff)
    least: dict[str, Any] = {"least": None, "least_reached": None}
    if cell.least:
        if credit is None:
            raise ValueError("there is no credit to compare with")
        f = flows(day, made.times, cutoff)
        most = np.array(credit.limits) / MILLION
        saved = (1 - result["delay"]) * f.possible * (1 - 1e-9)  # room for rounding
        limit, reached = least_credit(f, most, saved)
        gap = reached - limit
        if not -1e-6 * f.possible <= gap <= 1e-6 * f.possible:
            raise RuntimeError(f"the least credit was not proved: {cell.key}, {limit}, {reached}")
        least = {"least": max(0.0, limit) * MILLION, "least_reached": reached * MILLION}
    return (
        {"key": cell.key, "kind": cell.kind, "day": cell.day, "policy": cell.policy}
        | {"limit": cell.limit, "source": cell.source, "split": cell.split, "hours": cell.hours}
        | result
        | {"waited": waiting(journal, reserves, cutoff)["waited"]}
        | asdict(used)
        | least
        | runner.solver_counts(run)
        | {"inputs": inputs, "journal": fingerprint(journal)}
        | {"slowest": max(policy.microseconds) / 1e6}
    )


def source_hash() -> str:
    """The code behind the days, plus this file."""
    return limits.source_hash() + runner.file_hash(Path(__file__))


def credit_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
