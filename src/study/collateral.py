"""Days on which central bank loans must be backed by bonds, and what the bonds were doing.

The plan is docs/PLAN_COLLATERAL.md. Days come from `study.limits`, loans from `gaia.credit` and
bonds from `gaia.collateral`.
"""

import tomllib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from gaia.collateral import WHOLE, Collateral
from gaia.credit import Credit
from gaia.economy import Day
from gaia.engine import run_day
from gaia.journal import Kind, Record, fingerprint
from study import credit, limits, runner
from study.chaps import waiting
from study.credit import HOUR, borrowing
from study.limits import make, split_day, threshold
from study.metrics import measure
from study.reaction import Lab

PLAN = runner.ROOT / "scenarios" / "collateral.toml"
UPFRONT = -1  # in place of a wait: everything is pledged at the start


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


# What the bonds were doing


@dataclass(frozen=True, slots=True)
class Pledging:
    """Bonds are set aside from when they are sent until they are back."""

    pledges: int
    aside: int  # market value set aside x seconds, up to the cutoff
    aside_peak: int  # the sum of each bank's own peak
    aside_most: int  # the most set aside by all banks at once
    aside_close: int


def pledging(journal: Sequence[Record], cutoff: int) -> Pledging:
    """Read from the journal alone."""
    held: defaultdict[str, int] = defaultdict(int)
    peak: defaultdict[str, int] = defaultdict(int)
    count = area = total = most = last = 0
    for record in journal:
        if record.kind not in (Kind.OPENING, Kind.PLEDGE, Kind.TAKE_BACK, Kind.DELIVERY):
            continue
        area += total * (record.time - last)
        last = record.time
        count += record.kind is Kind.PLEDGE
        for account, amount in record.lines:
            if account.name in ("bonds_sent", "bonds_pledged", "bonds_returning"):
                held[account.entity] += amount
                total += amount
        most = max(most, total)
        for owner, amount in held.items():
            peak[owner] = max(peak[owner], amount)
    return Pledging(count, area + total * (cutoff - last), sum(peak.values()), most, total)


type Positions = dict[str, tuple[int, int]]


def at_close(journal: Sequence[Record]) -> Positions:
    """For each borrower, what it still owes the central bank and the bonds pledged there. Bonds
    on their way do not count.
    """
    found: dict[str, defaultdict[str, int]] = {
        name: defaultdict(int) for name in ("central_bank_borrowing", "bonds_pledged")
    }
    for record in journal:
        for account, amount in record.lines:
            if account.name in found:
                found[account.name][account.entity] += amount
    owed, pledged = found.values()
    return {b: (-amount, pledged[b]) for b, amount in owed.items() if amount}


def worst_loss(close: Positions, haircut: int, fall: float, other: int) -> float:
    """What the central bank loses if the bank worst for it fails at the close, and the bonds it
    pledged then sell for `fall` less.

    Bonds were pledged with `haircut`. `other` asks what would happen with bonds that have another
    one, pledged so as to back the same loans.
    """
    scale = (WHOLE - haircut) / (WHOLE - other)
    return max([0.0, *(owed - pledged * scale * (1 - fall) for owed, pledged in close.values())])


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day under the simple rule, with one way of pledging."""

    kind: str  # "simple" or "chaps"
    seed: int
    day: int
    limit: float = 0.0  # the most a bank may owe, as a share of its opening reserves
    wait: int = UPFRONT  # minutes for bonds to move
    start: float = 0.0  # the share of opening reserves that bonds back from the start, if not all
    keep: bool = True
    split: int = 0
    describe: bool = False

    @property
    def key(self) -> str:
        what = f"{self.limit}|{self.wait}|{self.start}|{self.keep}|{self.split}|{self.describe}"
        return f"{self.kind}|{self.seed}|{self.day}|{what}"


def credit_for(cell: Cell, day: Day, cutoff: int) -> Credit | None:
    upfront = cell.wait == UPFRONT
    if cell.wait < UPFRONT or not 0 <= cell.start <= cell.limit or (upfront and cell.start):
        raise ValueError(f"not a way of pledging: {cell.key}")
    if not cell.limit:
        if upfront and cell.keep:
            return None
        raise ValueError(f"nothing to pledge for: {cell.key}")
    p, reserves = plan(), day.opening.reserves
    most = tuple(round(cell.limit * r) for r in reserves)
    start = most if upfront else tuple(round(cell.start * r) for r in reserves)
    none = (0,) * len(most)
    bonds = Collateral(none, none, p["haircut"], 0)  # only for the arithmetic
    owned, pledged = (tuple(bonds.needed(x) for x in amounts) for amounts in (most, start))
    collateral = Collateral(owned, pledged, p["haircut"], max(0, cell.wait) * 60, cell.keep)
    return Credit(most, cutoff - p["last_loan_hours"] * HOUR, collateral=collateral)


def run_cell(cell: Cell) -> dict[str, Any]:
    made, p = make(cell.kind, cell.seed, cell.day), plan()
    label = {"key": cell.key, "kind": cell.kind, "day": cell.day}
    inputs, day, cutoff = made.day.fingerprint, made.day, made.cutoff
    if cell.describe:
        return label | limits.describe(made) | {"inputs": inputs}
    if cell.split:
        day = split_day(day, threshold(made, cell.split))
    policy = runner.Timed(runner.POLICIES[p["rule"]][0]())
    run = run_day(day.opening, day.obligations, made.times, cutoff, policy,
                  credit=credit_for(cell, day, cutoff), audit_every_step=False)  # fmt: skip
    if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
        raise RuntimeError(f"the ledger rejected something: {cell.key}")
    journal, reserves = run.ledger.journal, day.opening.reserves
    result = asdict(measure(journal, reserves, cutoff))
    del result["drawn"]  # it follows payments only, and loans move money too
    close = at_close(journal)
    losses = {
        loss_name(fall, other): worst_loss(close, p["haircut"], fall, other)
        for other in p["other_haircuts"]
        for fall in p["price_falls"]
    }
    return (
        label
        | {"limit": cell.limit, "wait": cell.wait, "start": cell.start, "keep": cell.keep}
        | {"split": cell.split}
        | result
        | {"waited": waiting(journal, reserves, cutoff)["waited"]}
        | asdict(borrowing(journal, cutoff))
        | asdict(pledging(journal, cutoff))
        | losses
        | {"inputs": inputs, "journal": fingerprint(journal)}
        | {"slowest": max(policy.microseconds) / 1e6}
    )


def loss_name(fall: float, haircut: int) -> str:
    return f"loss_{fall:.0%}_{haircut}".replace("%", "")


def source_hash() -> str:
    """The code behind the days, plus this file."""
    return credit.source_hash() + runner.file_hash(Path(__file__))


def collateral_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
