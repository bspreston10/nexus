"""Days built from published CHAPS figures. The plan is docs/PLAN_REAL_DATA.md.

Payment sizes follow a lognormal curve cut off at the largest payment allowed. All of a day's
payments are drawn, then the small ones are left out. Some of the rest are reversed, so that no bank
ends the day owing far more than it receives. Money is in whole pounds.
"""

import math
import tomllib
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from functools import cache
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

from contract import Obligation
from gaia.economy import Day, split
from gaia.engine import run_day
from gaia.journal import Kind, Record, fingerprint
from gaia.ledger import Opening
from study import reaction, runner
from study.metrics import measure
from study.reaction import Lab

PLAN = runner.ROOT / "scenarios" / "chaps.toml"
# Each source of randomness has its own stream, clear of those used by `gaia.economy`.
STREAMS = {"count": 10, "sizes": 11, "times": 12, "banks": 13, "order": 14}
MILLION = 1_000_000


@dataclass(frozen=True, slots=True)
class Setting:
    """See scenarios/chaps.toml for what each means and where it comes from."""

    name: str
    payments: float
    median: float
    mean: float
    largest: int
    smallest: int
    daily_log_sd: float
    bank_shares: tuple[float, ...]
    reserve_share: float
    net_owed: float
    submitted: tuple[float, ...]
    day_seconds: int
    decision_seconds: int
    equity_share: float

    @property
    def decision_times(self) -> tuple[int, ...]:
        regular = range(self.decision_seconds, self.day_seconds, self.decision_seconds)
        return (*regular, self.day_seconds)


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


def settings() -> dict[str, Setting]:
    """The main setting and each variation, by name."""
    raw = plan()
    for values in (raw["main"], *raw["variants"].values()):
        for name in ("bank_shares", "submitted"):
            if name in values:
                values[name] = tuple(values[name])
    main = Setting(name="main", **raw["main"])
    return {"main": main} | {n: replace(main, name=n, **v) for n, v in raw["variants"].items()}


@cache
def fit_sizes(median: float, mean: float, largest: float) -> tuple[float, float]:
    """The mean and spread of log size that give this median and mean once sizes are cut off."""
    normal, top = NormalDist(), math.log(largest)

    def centre(sd: float) -> float:
        """The log mean that puts half of what is left below the median."""
        low, high = math.log(median) - 1, math.log(median) + 5
        for _ in range(100):
            mu = (low + high) / 2
            half = normal.cdf((math.log(median) - mu) / sd) / normal.cdf((top - mu) / sd)
            low, high = (mu, high) if half > 0.5 else (low, mu)
        return low

    low, high = 0.5, 6.0
    for _ in range(100):
        sd = (low + high) / 2
        mu = centre(sd)
        found = math.exp(mu + sd**2 / 2) * normal.cdf((top - mu) / sd - sd)
        found /= normal.cdf((top - mu) / sd)
        low, high = (sd, high) if found < mean else (low, sd)
    if high == 6.0:
        raise ValueError("no spread up to 6 gives this mean")
    return centre(low), low


@cache
def receiver_weights(shares: tuple[float, ...]) -> tuple[float, ...]:
    """Weights that make each bank receive the same share as it sends, on average.

    A bank cannot pay itself, so weighting receivers by size would give the largest too little.
    Here bank i sends a share q_i, and picks j with weight w_j among the others. Flows are then the
    same in both directions, in proportion to w_i x w_j, if w_i x (the sum of the others) = q_i.
    """
    sent = np.array(shares) / sum(shares)
    if sent.max() >= 0.5:
        raise ValueError("a bank with half of all payments cannot receive as much as it sends")
    w = np.sqrt(sent)
    for _ in range(10_000):
        w = np.sqrt(w * sent / (w.sum() - w))
    if not np.allclose(w * (w.sum() - w), sent, rtol=1e-9):
        raise ValueError("no weights were found for these shares")
    return tuple(w.tolist())


@dataclass(frozen=True, slots=True)
class Payments:
    """Every payment of a day, in order of arrival, before any is left out or reversed."""

    amounts: np.ndarray
    times: np.ndarray
    senders: np.ndarray
    receivers: np.ndarray


def _stream(seed: int, day: int, name: str) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(day, STREAMS[name])))


def draw_payments(s: Setting, seed: int, day: int) -> Payments:
    counts = _stream(seed, day, "count")
    # The -sd²/2 term keeps the mean count at `payments` whatever the spread.
    busy = math.exp(s.daily_log_sd * counts.standard_normal() - s.daily_log_sd**2 / 2)
    count = int(counts.poisson(s.payments * busy))

    log_mean, log_sd = fit_sizes(s.median, s.mean, s.largest)
    sizes = _stream(seed, day, "sizes")
    logs = log_mean + log_sd * sizes.standard_normal(count)
    while (over := np.flatnonzero(logs > math.log(s.largest))).size:
        logs[over] = log_mean + log_sd * sizes.standard_normal(over.size)
    amounts = np.maximum(1, np.rint(np.exp(logs))).astype(np.int64)

    # The curve, read backwards, turns an even draw into a time of arrival.
    marks = np.linspace(0, s.day_seconds, len(s.submitted))
    even = 100 * _stream(seed, day, "times").random(count)
    times = np.interp(even, (0.0, *s.submitted), (0.0, *marks)).astype(np.int64)
    times = np.sort(np.minimum(times, s.day_seconds - 1))

    weights = np.array(receiver_weights(s.bank_shares))
    picks = _stream(seed, day, "banks").random((count, 2))
    senders = _pick(np.array(s.bank_shares), picks[:, 0])
    receivers = np.empty(count, dtype=np.int64)
    for bank in range(len(weights)):
        others = weights.copy()
        others[bank] = 0.0
        own = senders == bank
        receivers[own] = _pick(others, picks[own, 1])
    return Payments(amounts, times, senders, receivers)


def _pick(weights: np.ndarray, u: np.ndarray) -> np.ndarray:
    """Indices with probability proportional to weight, from even draws."""
    cumulative = np.cumsum(weights)
    found: np.ndarray = np.searchsorted(cumulative, u * cumulative[-1], side="right")
    return found


def owed(net: Sequence[int]) -> int:
    """What net payers owe in total, given what each bank sends less what it receives."""
    return sum(x for x in net if x > 0)


def balance(
    trades: Sequence[tuple[int, int, int]], banks: int, limit: float, order: Sequence[int]
) -> list[tuple[int, int, int]]:
    """Reverse payments, tried in the given order, until net payers owe at most `limit` of value.

    A trade is (sender, receiver, amount). One is reversed only if that brings banks closer to
    balance. It stops short of the limit if no reversal helps any more.
    """
    trades = list(trades)
    net = [0] * banks
    for sender, receiver, amount in trades:
        net[sender] += amount
        net[receiver] -= amount
    goal = limit * sum(amount for *_, amount in trades)
    changed = True
    while changed and owed(net) > goal:
        changed = False
        for k in order:
            sender, receiver, amount = trades[k]
            before = abs(net[sender]) + abs(net[receiver])
            after = abs(net[sender] - 2 * amount) + abs(net[receiver] + 2 * amount)
            if after < before:
                net[sender] -= 2 * amount
                net[receiver] += 2 * amount
                trades[k] = receiver, sender, amount
                changed = True
                if owed(net) <= goal:
                    break
    return trades


def draw_day(s: Setting, seed: int, index: int) -> Day:
    return build_day(s, seed, index, draw_payments(s, seed, index))


def build_day(s: Setting, seed: int, index: int, p: Payments) -> Day:
    """Leaves out the small payments, balances the banks and adds the opening balances."""
    kept = np.flatnonzero(p.amounts >= s.smallest)
    columns = (p.senders, p.receivers, p.amounts)
    trades = list(zip(*(c[kept].tolist() for c in columns), strict=True))
    order = _stream(seed, index, "order").permutation(len(trades)).tolist()
    trades = balance(trades, len(s.bank_shares), s.net_owed, order)
    obligations = tuple(
        Obligation(
            payment_id=f"c{index:05d}-p{k:06d}",
            sender=sender,
            receiver=receiver,
            amount=amount,
            recognized_at=time,
            release_at=time,
            due_at=s.day_seconds,
        )
        for k, time, (sender, receiver, amount) in zip(
            kept.tolist(), p.times[kept].tolist(), trades, strict=True
        )
    )
    return Day(index, _opening(s, obligations), obligations)


def _opening(s: Setting, obligations: Sequence[Obligation]) -> Opening:
    """As in `gaia.economy`: deposits cover the day's payments, so they never block one."""
    average = s.payments * s.mean
    reserves = split(round(s.reserve_share * average), s.bank_shares)
    deposits = split(round(average), s.bank_shares)
    for o in obligations:
        deposits[o.sender] += o.amount
    equity = [round(s.equity_share * d) for d in deposits]
    return Opening(tuple(reserves), tuple(deposits), tuple(equity))


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day under one policy. With no policy, it describes the day itself."""

    setting: Setting
    seed: int
    day: int
    policy: str | None = None

    @property
    def key(self) -> str:
        """Includes every setting, so results saved under other settings are never reused."""
        return f"{self.policy}|{self.seed}|{self.day}|{self.setting}"


def describe(cell: Cell) -> dict[str, Any]:
    p = draw_payments(cell.setting, cell.seed, cell.day)
    return describe_day(cell.setting, p, build_day(cell.setting, cell.seed, cell.day, p))


def describe_day(s: Setting, p: Payments, day: Day) -> dict[str, Any]:
    """The day's features that have a published figure to compare with."""
    sent, received = [0] * len(s.bank_shares), [0] * len(s.bank_shares)
    marks = np.linspace(0, s.day_seconds, len(s.submitted)).tolist()
    submitted = [0] * len(marks)
    for o in day.obligations:
        sent[o.sender] += o.amount
        received[o.receiver] += o.amount
        # The first mark that the payment has arrived by.
        submitted[int(np.searchsorted(marks, o.release_at))] += o.amount
    return {
        "variant": s.name,
        "day": day.index,
        "payments": len(p.amounts),
        "value": int(p.amounts.sum()),
        "median": float(np.median(p.amounts)),
        "under_10k": int(np.count_nonzero(p.amounts < 10_000)),
        "up_to_1m": int(np.count_nonzero(p.amounts <= MILLION)),
        "value_over_1m": int(p.amounts[p.amounts > MILLION].sum()),
        "largest": int(p.amounts.max()),
        "kept": len(day.obligations),
        "kept_value": sum(sent),
        "sent": " ".join(map(str, sent)),
        "owed": owed([a - b for a, b in zip(sent, received, strict=True)]),
        "submitted": " ".join(map(str, submitted)),
        "inputs": day.fingerprint,
    }


def waiting(journal: Sequence[Record], reserves: Sequence[int], cutoff: int) -> dict[str, int]:
    """Value x seconds waited, and the part due to giants: payments larger than everything their
    sender holds at the start of the day.
    """
    due: dict[str, Obligation] = {}
    settled: dict[str, int] = {}
    for record in journal:
        if record.obligation is not None:
            due[record.obligation.payment_id] = record.obligation
        if record.kind is Kind.SETTLEMENT:
            settled.update((payment_id, record.time) for payment_id, _ in record.transitions)
    waited = {k: o.amount * (settled.get(k, cutoff) - o.release_at) for k, o in due.items()}
    giants = [k for k, o in due.items() if o.amount > reserves[o.sender]]
    return {
        "waited": sum(waited.values()),
        "giants": len(giants),
        "giant_value": sum(due[k].amount for k in giants),
        "giant_waited": sum(waited[k] for k in giants),
    }


def run_cell(cell: Cell) -> dict[str, Any]:
    if cell.policy is None:
        return {"key": cell.key} | describe(cell)
    s = cell.setting
    day = draw_day(s, cell.seed, cell.day)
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
    journal, reserves = run.ledger.journal, day.opening.reserves
    return (
        {"key": cell.key, "variant": s.name, "day": cell.day, "policy": cell.policy}
        | asdict(measure(journal, reserves, s.day_seconds))
        | waiting(journal, reserves, s.day_seconds)
        | runner.solver_counts(run)
        | {"inputs": day.fingerprint, "journal": fingerprint(journal)}
        | {"slowest": max(policy.microseconds) / 1e6}
    )


def source_hash() -> str:
    """The code behind the reserve study, whose `Lab` this one uses, plus this file."""
    return reaction.source_hash() + runner.file_hash(Path(__file__))


def chaps_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
