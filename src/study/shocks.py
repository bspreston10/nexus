"""Days of bond trading on which credit stops, haircuts rise or dealers fail.

The plan is docs/PLAN_CONTAGION.md. The days are those of `study.securities`.
"""

import tomllib
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from contract.trades import Trade
from gaia.journal import Kind, Record, Status, fingerprint
from gaia.securities import Failure, Holdings, SecuritiesLedger, Terms, run_trades
from nexus.trades import Backup
from study import runner, securities
from study.reaction import Lab
from study.securities import ONE, POLICIES, TradeDay, lending, settled_at

PLAN = runner.ROOT / "scenarios" / "shocks.toml"
BACKUP = "backup"
STRIKES, STAND_INS = 100, 101  # streams of random numbers that Phase 13 does not use
GROUPS = {"": (), "largest": (0,), "middle": (9,), "three": (0, 1, 2)}  # by rank, of 19 dealers
FALLS = (2, 5, 10, 20)  # per cent, for what the central bank could lose


@cache
def plan() -> dict[str, Any]:
    """This study's settings, with the market they are for."""
    return tomllib.loads(PLAN.read_text()) | {"market": securities.plan()}


def strikes_at(seed: int, day: int) -> int:
    """When the shock strikes. The same second for every way of settling."""
    s = plan()["settings"]
    return int(_stream(seed, day, STRIKES).integers(s["earliest"], s["latest"]))


def _stream(seed: int, day: int, number: int) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(day, number)))


# The days


@dataclass(frozen=True, slots=True)
class BrokenDay:
    day: TradeDay
    stand_ins: dict[str, str]  # a trade that replaces another, and the one it replaces


def usual(seed: int, day: int, scarce: float) -> TradeDay:
    p = securities.plan()
    cover, largest = p["settings"]["cover"], p["market"]["largest"]
    return securities.make(seed, day, cover, scarce, False, largest)


def without(
    seed: int, day: int, scarce: float, failing: Sequence[int], strike: int, wait: int | None
) -> BrokenDay:
    """The usual day until the strike. After it nobody trades with those who failed, and the
    others cover what they have bought and sold since the last time, lost trades included. With
    `wait`, surviving dealers replace each lost trade after that many seconds, with a client.
    """
    p = securities.plan()
    m, every = p["market"], p["settings"]["cover"]
    start = usual(seed, day, scarce)
    rows = _alive(securities.draw_trades(seed, day, m["largest"]), failing, strike)
    covers = securities.covering(rows, every, securities._stream(seed, day, "covers"))
    rows = np.vstack([rows, _alive(covers, failing, strike)])
    rows = rows[np.argsort(rows[:, 0], kind="stable")]
    trades = [_trade(f"t{k:05d}", row) for k, row in enumerate(rows.tolist())]
    stand_ins: dict[str, str] = {}
    if wait is not None:
        rng, clients = _stream(seed, day, STAND_INS), sum(m["clients"])
        extra = []
        for t in trades:
            who = {t.buyer, t.seller} - set(failing)
            if t.agreed_at > strike or len(who) != 1 or (dealer := who.pop()) >= m["dealers"]:
                continue
            client = m["dealers"] + int(rng.integers(clients))
            sides = (dealer, client) if dealer == t.buyer else (client, dealer)
            # A second later at the earliest, because the ledger must first hear of the failure.
            extra.append([strike + max(1, wait), *sides, t.bond, t.amount])
            trades.append(_trade(f"r{t.trade_id}", extra[-1]))
            stand_ins[f"r{t.trade_id}"] = t.trade_id
        rows = np.vstack([rows, np.array(extra, dtype=np.int64).reshape(-1, 5)])
    # Clients can pay and deliver whatever happens, as in Phase 13.
    opening = _larger(start.opening, securities.holdings(rows, scarce))
    return BrokenDay(TradeDay(opening, tuple(trades), start.cutoff, start.dealers), stand_ins)


def _alive(rows: np.ndarray, failing: Sequence[int], strike: int) -> np.ndarray:
    kept: np.ndarray = rows[(rows[:, 0] <= strike) | ~np.isin(rows[:, 1:3], failing).any(axis=1)]
    return kept


def _trade(name: str, row: Sequence[int]) -> Trade:
    time, buyer, seller, bond, amount = row
    return Trade(name, buyer, seller, bond, amount, time, time)


def _larger(a: Holdings, b: Holdings) -> Holdings:
    money = np.maximum(a.money, b.money).tolist()
    bonds = np.maximum(a.bonds, b.bonds).tolist()
    return Holdings(tuple(money), tuple(tuple(row) for row in bonds))


# What happened


@dataclass(frozen=True, slots=True)
class Damage:
    value: int  # of all trades agreed, but for the cancelled ones
    unsettled: int
    others_value: int  # the same without the trades of the group that fails
    others_unsettled: int
    value_after: int  # agreed at the strike or later
    waited_after: int  # value x seconds waited since the strike
    delay_after: float  # that, over what it would be if nothing had settled since
    open_trades: int  # not settled when a party to them failed
    open_value: int
    sold: int  # of that, what others had sold to those who failed, net by bond and by seller
    bought: int  # and bought from them


def damage(
    trades: Iterable[Trade], journal: Sequence[Record], strike: int, cutoff: int, group: set[int]
) -> Damage:
    """Read from the journal alone, given the terms of the trades."""
    agreed = {i for r in journal if r.kind is Kind.TRADE for i, _ in r.transitions}
    lost = {i for r in journal for i, status in r.transitions if status is Status.CANCELLED}
    done = {i: bonds for i, (bonds, _) in settled_at(journal).items()}
    totals: defaultdict[str, int] = defaultdict(int)
    net: defaultdict[tuple[int, int], int] = defaultdict(int)
    possible = 0
    for t in trades:
        if t.trade_id not in agreed:
            continue
        if t.trade_id in lost:
            totals["open_trades"] += 1
            totals["open_value"] += t.amount
            if t.seller not in group:
                net[t.seller, t.bond] += t.amount
            elif t.buyer not in group:
                net[t.buyer, t.bond] -= t.amount
            continue
        end = done.get(t.trade_id)
        others = not group & {t.buyer, t.seller}
        since = max(t.agreed_at, strike)
        totals["value"] += t.amount
        totals["others_value"] += others * t.amount
        if end is None:
            totals["unsettled"] += t.amount
            totals["others_unsettled"] += others * t.amount
        totals["value_after"] += (t.agreed_at >= strike) * t.amount
        totals["waited_after"] += t.amount * max(0, (cutoff if end is None else end) - since)
        possible += t.amount * (cutoff - since)
    sold = sum(x for x in net.values() if x > 0)
    return Damage(
        value=totals["value"],
        unsettled=totals["unsettled"],
        others_value=totals["others_value"],
        others_unsettled=totals["others_unsettled"],
        value_after=totals["value_after"],
        waited_after=totals["waited_after"],
        delay_after=totals["waited_after"] / possible,
        open_trades=totals["open_trades"],
        open_value=totals["open_value"],
        sold=sold,
        bought=sold - sum(net.values()),
    )


def lender_losses(ledger: SecuritiesLedger) -> dict[str, float]:
    """What the central bank would lose if the bonds of those who failed sold for less."""
    shown = ledger.snapshot(ledger.state.time)
    owed = {i: max(0, -int(shown.money[i])) for i in ledger.failed}
    held = {i: int(shown.bonds[i].sum()) for i in ledger.failed}
    out: dict[str, float] = {"failed_loan": sum(owed.values())}
    for fall in FALLS:
        out[f"lender_{fall}"] = sum(max(0.0, owed[i] - held[i] * (100 - fall) / 100) for i in owed)
    return out


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day, settled in one way, with what goes wrong."""

    seed: int
    day: int
    policy: str
    every: int = 0  # seconds between batches. 0 decides whenever a trade is ready
    credit: bool = False
    outage: int = 0  # seconds without credit from the strike. As long as the day means for good
    haircut: int = 0  # the haircut from the strike, or 0 for no change
    group: str = ""  # whose trades the others' damage leaves out
    fails: bool = False  # whether that group fails
    replace: int = -1  # seconds until lost trades are replaced, or -1 for never
    scarce: float = 1.0

    @property
    def key(self) -> str:
        return "|".join(str(getattr(self, name)) for name in self.__slots__)


def shocks(cell: Cell, strike: int, cutoff: int) -> list[Failure | Terms]:
    usual_haircut = securities.plan()["settings"]["haircut"]
    if ((cell.outage or cell.haircut) and not cell.credit) or (cell.outage and cell.haircut):
        raise ValueError(f"one change of terms at most, and only with credit: {cell.key}")
    if (cell.fails and not cell.group) or (cell.replace >= 0 and not cell.fails):
        raise ValueError(f"a failure needs a group, and only it loses trades: {cell.key}")
    out: list[Failure | Terms] = []
    if cell.fails:
        out += [Failure(strike, who) for who in GROUPS[cell.group]]
    if cell.haircut:
        out.append(Terms(strike, cell.haircut))
    if cell.outage:
        out.append(Terms(strike, None))
        if strike + cell.outage < cutoff:
            out.append(Terms(strike + cell.outage, usual_haircut))
    return out


def run_cell(cell: Cell) -> dict[str, Any]:
    strike, group = strikes_at(cell.seed, cell.day), GROUPS[cell.group]
    if cell.fails:
        wait = cell.replace if cell.replace >= 0 else None
        broken = without(cell.seed, cell.day, cell.scarce, group, strike, wait)
    else:
        broken = BrokenDay(usual(cell.seed, cell.day, cell.scarce), {})
    day = broken.day
    events = shocks(cell, strike, day.cutoff)
    if (cell.policy == ONE) != (cell.every == 0):
        raise ValueError(f"only batches need a time between them: {cell.key}")
    times: Iterable[int] | None = range(0, day.cutoff + 1, cell.every) if cell.every else None
    if cell.policy == BACKUP:
        times = {*(times or ()), *(t.ready_at for t in day.trades), *(e.time for e in events)}
        policy: Any = Backup(cell.every)
    else:
        policy = POLICIES[cell.policy]()
    haircut = securities.plan()["settings"]["haircut"] if cell.credit else None
    run = run_trades(day.opening, day.trades, None if times is None else sorted(times), day.cutoff,
                     policy, haircut=haircut, audit_every_step=False, shocks=events,
                     stand_ins=broken.stand_ins)  # fmt: skip
    journal = run.ledger.journal
    return (
        {"key": cell.key}
        | {k: v for k, v in asdict(cell).items() if k != "seed"}
        | {"strike": strike}
        | asdict(damage(day.trades, journal, strike, day.cutoff, set(group)))
        | lender_losses(run.ledger)
        | lending(journal, day.cutoff)
        | {"decisions": len(run.proposals), "journal": fingerprint(journal)}
    )


def source_hash() -> str:
    """Everything that can change a row, plus this file."""
    return securities.source_hash() + runner.file_hash(Path(__file__))


def shocks_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
