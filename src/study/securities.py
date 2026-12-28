"""Days of trading in UK government bonds, and one day settled in one way.

The plan is docs/PLAN_SECURITIES.md. Trades settle in the ledger of `gaia.securities`.
"""

import math
import tomllib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from functools import cache, lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from contract.trades import Trade, TradePolicy
from gaia.journal import CENTRAL_BANK, Kind, Record, Status, fingerprint
from gaia.securities import Holdings, run_trades
from nexus.trades import NexusTrades, OneByOne, Together
from study import runner
from study.reaction import Lab

PLAN = runner.ROOT / "scenarios" / "securities.toml"
STREAMS = {"customers": 0, "dealers": 1, "covers": 2, "late": 3}
ONE, SIMPLE, SOLVER, APART = "one by one", "together", "NEXUS", "apart"
POLICIES: dict[str, type[TradePolicy]] = {ONE: OneByOne, SIMPLE: Together, SOLVER: NexusTrades}


@cache
def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


# The days


@dataclass(frozen=True, slots=True)
class TradeDay:
    opening: Holdings
    trades: tuple[Trade, ...]
    cutoff: int
    dealers: int


def falling(count: int, slope: float) -> np.ndarray:
    """Shares that fall with rank."""
    weights = 1 / np.arange(1, count + 1) ** slope
    shares: np.ndarray = weights / weights.sum()
    return shares


def dealer_shares() -> np.ndarray:
    m = plan()["market"]
    return falling(m["dealers"], m["dealer_slope"])


def bond_shares() -> np.ndarray:
    m = plan()["market"]
    bands = np.array(m["bands"]) / sum(m["bands"])
    return np.outer(bands, falling(m["bonds_per_band"], m["bond_slope"])).ravel()


@cache
def log_mean(mean: float, largest: int) -> float:
    """The lognormal's own parameter that gives this mean once the largest trades are cut off."""
    m = plan()["market"]
    sd, cap = m["log_sd"], math.log(largest)

    def below(x: float) -> float:
        return 0.5 * math.erfc(-x / math.sqrt(2))

    low, high = 0.0, cap
    for _ in range(100):
        mu = (low + high) / 2
        top = (cap - mu) / sd
        found = math.exp(mu + sd * sd / 2) * below(top - sd) / below(top)
        low, high = (mu, high) if found < mean else (low, mu)
    return low


def sizes(rng: np.random.Generator, mean: float, count: int, largest: int) -> np.ndarray:
    middle, sd = log_mean(mean, largest), plan()["market"]["log_sd"]
    drawn = rng.normal(middle, sd, count)
    while (over := drawn > math.log(largest)).any():
        drawn[over] = rng.normal(middle, sd, int(over.sum()))
    amounts: np.ndarray = np.maximum(1, np.rint(np.exp(drawn))).astype(np.int64)
    return amounts


def _stream(seed: int, day: int, name: str) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(day, STREAMS[name])))


def draw_trades(seed: int, day: int, largest: int) -> np.ndarray:
    """Rows of time, buyer, seller, bond and amount. Dealers come first, then clients."""
    m = plan()["market"]
    dealers, bonds = dealer_shares(), bond_shares()
    rng, rows, first = _stream(seed, day, "customers"), [], len(dealers)
    busier = m["customer_value"] / (1e6 * sum(m["turnover"]))
    kinds = zip(m["turnover"], m["mean_trade"], m["clients"], strict=True)
    for turnover, mean, clients in kinds:
        count = int(rng.poisson(busier * turnover * 1e6 / mean))
        amounts = sizes(rng, mean, count, largest)
        chance = np.clip(0.5 + rng.normal(0, m["lean"], len(bonds)) / 2, 0.02, 0.98)
        bond = rng.choice(len(bonds), count, p=bonds)
        client = first + rng.choice(clients, count, p=falling(clients, m["client_slope"]))
        dealer = rng.choice(len(dealers), count, p=dealers)
        buys = rng.random(count) < chance[bond]
        time = rng.integers(0, m["last_trade"], count)
        buyer, seller = np.where(buys, client, dealer), np.where(buys, dealer, client)
        rows.append(np.column_stack([time, buyer, seller, bond, amounts]))
        first += clients
    rng = _stream(seed, day, "dealers")
    count = int(rng.poisson(m["dealer_value"] / m["dealer_mean_trade"]))
    pairs = np.array([rng.choice(len(dealers), 2, replace=False, p=dealers) for _ in range(count)])
    amounts = sizes(rng, m["dealer_mean_trade"], count, largest)
    time = rng.integers(0, m["last_trade"], count)
    rows.append(np.column_stack([time, pairs, rng.choice(len(bonds), count, p=bonds), amounts]))
    found = np.vstack(rows)
    ordered: np.ndarray = found[np.argsort(found[:, 0], kind="stable")]
    return ordered


def covering(rows: np.ndarray, every: int, rng: np.random.Generator) -> np.ndarray:
    """The trades by which dealers undo, at regular times, what they have bought and sold since
    the last. They borrow or lend bonds against money, with a client each time.
    """
    m = plan()["market"]
    dealers, bonds, clients = m["dealers"], len(bond_shares()), sum(m["clients"])
    out = []
    for end in range(every, m["last_trade"] + 1, every):
        now = rows[(rows[:, 0] >= end - every) & (rows[:, 0] < end)]
        position = np.zeros((dealers + clients, bonds), dtype=np.int64)
        np.add.at(position, (now[:, 1], now[:, 3]), now[:, 4])
        np.subtract.at(position, (now[:, 2], now[:, 3]), now[:, 4])
        for dealer, bond in np.argwhere(position[:dealers]):
            left, sells = abs(position[dealer, bond]), position[dealer, bond] > 0
            client = dealers + int(rng.integers(clients))
            while left > 0:
                piece = min(left, m["cover_piece"])
                sides = (client, dealer) if sells else (dealer, client)
                out.append((end, *sides, bond, piece))
                left -= piece
    return np.array(out, dtype=np.int64).reshape(-1, 5)


@lru_cache(maxsize=4)
def make(seed: int, day: int, cover: int, scarce: float, late: bool, largest: int) -> TradeDay:
    m, s = plan()["market"], plan()["study"]
    rows = draw_trades(seed, day, largest)
    if cover:
        covers = covering(rows, cover, _stream(seed, day, "covers"))
        rows = np.vstack([rows, covers])
        rows = rows[np.argsort(rows[:, 0], kind="stable")]
    delay = np.zeros(len(rows), dtype=np.int64)
    if late:
        sold = np.flatnonzero(rows[:, 2] >= m["dealers"])
        order = _stream(seed, day, "late").permutation(sold)
        before = np.cumsum(rows[order, 4]) - rows[order, 4]
        share = s["late_share"] * rows[sold, 4].sum()
        delay[order[before < share]] = s["late_by"]
    trades = tuple(
        Trade(f"t{k:05d}", buyer, seller, bond, amount, time, time + wait)
        for k, ((time, buyer, seller, bond, amount), wait) in enumerate(
            zip(rows.tolist(), delay.tolist(), strict=True)
        )
    )
    return TradeDay(holdings(rows, scarce), trades, m["cutoff"], m["dealers"])


def holdings(rows: np.ndarray, scarce: float) -> Holdings:
    """Clients can always pay and deliver. Dealers have a share of a usual day's trading."""
    p = plan()
    m, s = p["market"], p["settings"]
    people, usual = m["dealers"] + sum(m["clients"]), m["customer_value"] + m["dealer_value"]
    money = np.zeros(people, dtype=np.int64)
    bonds = np.zeros((people, len(bond_shares())), dtype=np.int64)
    np.add.at(money, rows[:, 1], rows[:, 4])
    np.add.at(bonds, (rows[:, 2], rows[:, 3]), rows[:, 4])
    shares = dealer_shares()
    money[: len(shares)] = np.rint(scarce * s["own_money"] * usual * shares)
    each = np.outer(shares, bond_shares())
    bonds[: len(shares)] = np.rint(scarce * s["own_bonds"] * usual * each)
    return Holdings(tuple(money.tolist()), tuple(tuple(row) for row in bonds.tolist()))


# What happened


@dataclass(frozen=True, slots=True)
class Outcome:
    trades: int
    value: int
    settled: int
    settled_value: int
    waited: int  # value x seconds from agreement to settlement, or to the cutoff
    possible: int  # the same if nothing settled
    delay: float
    dealer_tail: float  # delay of the worst tenth of dealers, over the trades they are part of
    unmatched: int  # value x seconds during which only one side had delivered


def outcome(day: TradeDay, done: dict[str, tuple[int | None, int | None]]) -> Outcome:
    """`done` gives when the bonds and the money of each trade moved. Missing means never."""
    waited, possible = np.zeros(day.dealers), np.zeros(day.dealers)
    total = most = settled = settled_value = unmatched = 0
    for t in day.trades:
        bonds, money = done.get(t.trade_id, (None, None))
        both = bonds is not None and money is not None
        ends = [day.cutoff if x is None else x for x in (bonds, money)]
        wait, whole = t.amount * (max(ends) - t.agreed_at), t.amount * (day.cutoff - t.agreed_at)
        unmatched += t.amount * (max(ends) - min(ends))
        total, most = total + wait, most + whole
        settled, settled_value = settled + both, settled_value + both * t.amount
        for who in {t.buyer, t.seller}:
            if who < day.dealers:
                waited[who] += wait
                possible[who] += whole
    active = possible > 0
    worst = np.sort(waited[active] / possible[active])[-math.ceil(day.dealers / 10) :]
    value = sum(t.amount for t in day.trades)
    return Outcome(len(day.trades), value, settled, settled_value, total, most, total / most,
                   float(worst.mean()), unmatched)  # fmt: skip


def settled_at(journal: Sequence[Record]) -> dict[str, tuple[int | None, int | None]]:
    """Read from the journal alone. Bonds and money always move together there."""
    return {
        trade_id: (record.time, record.time)
        for record in journal
        if record.kind is Kind.SETTLEMENT
        for trade_id, status in record.transitions
        if status is Status.SETTLED
    }


def lending(journal: Sequence[Record], cutoff: int) -> dict[str, int]:
    """Automatic credit: the most owed at once, value x seconds owed, and what is owed last."""
    owed = peak = in_use = last = 0
    for record in journal:
        change = sum(
            amount
            for account, amount in record.lines
            if account.entity == CENTRAL_BANK and account.name == "loans"
        )
        if change:
            in_use += owed * (record.time - last)
            owed, last = owed + change, record.time
            peak = max(peak, owed)
    return {"peak": peak, "in_use": in_use + owed * (cutoff - last), "unpaid": owed}


def apart(day: TradeDay) -> dict[str, tuple[int | None, int | None]]:
    """Bonds and money move separately, each as soon as its sender has it and never waiting for
    the other. Nothing protects whoever goes first. There is no credit.
    """
    money = list(day.opening.money)
    bonds = {(i, j): x for i, row in enumerate(day.opening.bonds) for j, x in enumerate(row)}
    moved: dict[str, list[int | None]] = {t.trade_id: [None, None] for t in day.trades}
    arriving: defaultdict[int, list[Trade]] = defaultdict(list)
    for t in day.trades:
        if t.ready_at <= day.cutoff:
            arriving[t.ready_at].append(t)
    to_deliver: list[Trade] = []
    to_pay: list[Trade] = []
    for time in sorted(arriving):
        to_deliver += arriving[time]
        to_pay += arriving[time]
        while True:
            count = len(to_deliver) + len(to_pay)
            waiting = []
            for t in to_deliver:
                if bonds[t.seller, t.bond] < t.amount:
                    waiting.append(t)
                    continue
                bonds[t.seller, t.bond] -= t.amount
                bonds[t.buyer, t.bond] += t.amount
                moved[t.trade_id][0] = time
            to_deliver, waiting = waiting, []
            for t in to_pay:
                if money[t.buyer] < t.amount:
                    waiting.append(t)
                    continue
                money[t.buyer] -= t.amount
                money[t.seller] += t.amount
                moved[t.trade_id][1] = time
            to_pay = waiting
            if len(to_deliver) + len(to_pay) == count:
                break
    return {trade_id: (bond, cash) for trade_id, (bond, cash) in moved.items()}


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day settled in one way."""

    seed: int
    day: int
    policy: str  # a name in POLICIES, or APART
    every: int = 0  # seconds between batches. 0 decides whenever a trade is ready
    credit: bool = False
    scarce: float = 1.0  # multiplies dealers' own money and bonds
    cover: int = 3600  # seconds between covering trades. 0 for none
    late: bool = False  # some clients deliver late
    known: bool = False  # every trade is known from the opening
    largest: int = 1_000_000  # trade, in £1,000

    @property
    def key(self) -> str:
        what = f"{self.policy}|{self.every}|{self.credit}|{self.scarce}|{self.cover}"
        return f"{self.seed}|{self.day}|{what}|{self.late}|{self.known}|{self.largest}"


def run_cell(cell: Cell) -> dict[str, Any]:
    day = make(cell.seed, cell.day, cell.cover, cell.scarce, cell.late, cell.largest)
    if cell.known:
        trades = tuple(replace(t, agreed_at=0, ready_at=0) for t in day.trades)
        day = replace(day, trades=trades)
    label = {"key": cell.key, "day": cell.day, "policy": cell.policy, "every": cell.every}
    label |= {"credit": cell.credit, "scarce": cell.scarce, "cover": cell.cover}
    label |= {"late": cell.late, "known": cell.known, "largest": cell.largest}
    counts: dict[str, Any] = {"decisions": 0, "proven": None, "fallbacks": None}
    owed = {"peak": 0, "in_use": 0, "unpaid": 0}
    if cell.policy == APART:
        if cell.every or cell.credit:
            raise ValueError(f"bonds and money moving apart need no batches or credit: {cell.key}")
        return label | asdict(outcome(day, apart(day))) | owed | counts | {"journal": ""}
    if (cell.policy == ONE) != (cell.every == 0):
        raise ValueError(f"only batches need a time between them: {cell.key}")
    times = range(0, day.cutoff + 1, cell.every) if cell.every else None
    haircut = plan()["settings"]["haircut"] if cell.credit else None
    run = run_trades(day.opening, day.trades, times, day.cutoff, POLICIES[cell.policy](),
                     haircut=haircut, audit_every_step=False)  # fmt: skip
    journal = run.ledger.journal
    found = [dict(p.diagnostics) for p in run.proposals]
    counts["decisions"] = len(found)
    if cell.policy == SOLVER:
        proven = [d["value"] == d["value_bound"] for d in found]
        counts["proven"] = sum(proven)
        counts["fallbacks"] = sum(
            not ok and d["source"] == "rule" for ok, d in zip(proven, found, strict=True)
        )
    return (
        label
        | asdict(outcome(day, settled_at(journal)))
        | lending(journal, day.cutoff)
        | counts
        | {"journal": fingerprint(journal)}
    )


def source_hash() -> str:
    """Everything that can change a row, plus this file."""
    return runner.source_hash() + runner.file_hash(Path(__file__))


def securities_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
