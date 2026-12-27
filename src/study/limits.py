"""Days and arms for finding what limits settlement. The plan is docs/PLAN_WHAT_LIMITS.md.

Three things are here: CHAPS-like days with the largest payments corrected, days that mix features
of the simple and CHAPS-like ones, and a delay that no policy can beat. Money is in pounds on
CHAPS-like days, and in no particular currency on the others.
"""

import math
import tomllib
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any

import highspy
import numpy as np

from contract import Obligation
from gaia.economy import Day, split
from gaia.economy import draw_day as draw_simple_day
from gaia.engine import run_day
from gaia.journal import fingerprint
from gaia.ledger import Opening
from gaia.scenario import load
from study import chaps, runner
from study.chaps import Payments, Setting, balance, receiver_weights, waiting
from study.metrics import measure
from study.reaction import Lab

PLAN = runner.ROOT / "scenarios" / "limits.toml"
FEATURES = ("sizes", "banks", "reserves", "balance", "times", "count")
# Clear of the streams used by `gaia.economy` and `study.chaps`.
STREAMS = {"tapered": 15, "count": 20, "sizes": 21, "times": 22, "banks": 23, "shocks": 24}
STREAMS |= {"order": 25}
MILLION = 1_000_000
UNIT = 100 * MILLION  # the mean payment on mixed days
DEVIATIONS = 9.0  # how far a size curve is followed, in spreads


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


def _stream(seed: int, day: int, name: str) -> np.random.Generator:
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(day, STREAMS[name])))


# Payment sizes with a taper


@dataclass(frozen=True, slots=True)
class Curve:
    """A lognormal curve of payment sizes. exp(-size / taper) makes the largest ones rarer."""

    log_mean: float
    log_sd: float
    largest: float
    taper: float

    def grid(self, smallest: float = 0.0) -> tuple[np.ndarray, np.ndarray]:
        """Log sizes, evenly spaced, and the share of payments up to each."""
        low = self.log_mean - DEVIATIONS * self.log_sd
        if smallest:
            low = max(low, math.log(smallest))
        high = min(self.log_mean + DEVIATIONS * self.log_sd, math.log(self.largest))
        logs = np.linspace(low, high, 20_001)
        weight = np.exp(
            -(((logs - self.log_mean) / self.log_sd) ** 2) / 2 - np.exp(logs) / self.taper
        )
        up_to = np.concatenate([[0.0], np.cumsum((weight[1:] + weight[:-1]) / 2)])
        return logs, up_to / up_to[-1]

    def mean(self, smallest: float = 0.0) -> float:
        logs, up_to = self.grid(smallest)
        return float(np.sum(np.diff(up_to) * np.exp((logs[1:] + logs[:-1]) / 2)))

    def share_above(self, size: float) -> float:
        logs, up_to = self.grid()
        return 1 - float(np.interp(math.log(size), logs, up_to))

    def draw(self, even: np.ndarray, smallest: float = 0.0) -> np.ndarray:
        """Turns even draws from 0 to 1 into sizes."""
        logs, up_to = self.grid(smallest)
        sizes: np.ndarray = np.exp(np.interp(even, up_to, logs))
        return sizes


@cache
def fit_curve(median: float, mean: float, largest: float, taper: float) -> Curve:
    """The curve with this median and mean once the taper and the limit are applied."""

    def centred(sd: float) -> Curve:
        low, high = math.log(median) - 1, math.log(median) + 8
        for _ in range(45):
            middle = (low + high) / 2
            above = Curve(middle, sd, largest, taper).share_above(median)
            low, high = (middle, high) if above < 0.5 else (low, middle)
        return Curve(low, sd, largest, taper)

    low, high = 0.5, 8.0
    for _ in range(45):
        sd = (low + high) / 2
        low, high = (sd, high) if centred(sd).mean() < mean else (low, sd)
    if high == 8.0:
        raise ValueError("no spread up to 8 gives this mean")
    return centred(low)


def chaps_curve() -> Curve:
    s = chaps.settings()["main"]
    return fit_curve(s.median, s.mean, s.largest, plan()["taper"])


# CHAPS-like days with the largest payments corrected


def draw_payments(s: Setting, seed: int, day: int) -> Payments:
    """Phase 9's payments with new sizes. Their number, times and banks stay the same."""
    before = chaps.draw_payments(s, seed, day)
    even = _stream(seed, day, "tapered").random(len(before.amounts))
    curve = fit_curve(s.median, s.mean, s.largest, plan()["taper"])
    amounts = np.maximum(1, np.rint(curve.draw(even))).astype(np.int64)
    return replace(before, amounts=amounts)


def draw_chaps_day(seed: int, day: int) -> Day:
    s = chaps.settings()["main"]
    return chaps.build_day(s, seed, day, draw_payments(s, seed, day))


# Days that mix features


@dataclass(frozen=True, slots=True)
class World:
    """Settings of a mixed day."""

    chaps_sizes: bool
    bank_shares: tuple[float, ...]
    reserve_share: float  # of the day's expected value
    shock_log_sd: float  # daily shock to each bank's share of sending
    even_flows: bool  # each bank receives, on average, the share it sends before shocks
    net_owed: float  # the most that net payers may owe, as a share of value
    chaps_times: bool
    payments: float
    daily_log_sd: float


def mixed_world(levels: Sequence[bool]) -> World:
    """Each feature is at its simple level (False) or its CHAPS-like one (True)."""
    sizes, banks, reserves, balanced, times, count = levels
    simple = load(runner.ROOT / "scenarios" / "base.toml")
    s, curve = chaps.settings()["main"], chaps_curve()
    kept = curve.share_above(s.smallest)
    # Reserves are 6% of all value, but small payments are left out, so more of what is simulated.
    held = s.reserve_share * s.mean / (kept * curve.mean(s.smallest))
    ranks = range(1, simple.banks + 1)
    return World(
        chaps_sizes=sizes,
        bank_shares=s.bank_shares if banks else tuple(r**-simple.size_exponent for r in ranks),
        reserve_share=held if reserves else simple.reserve_share,
        shock_log_sd=0.0 if balanced else simple.shock_log_sd,
        even_flows=balanced,
        net_owed=s.net_owed if balanced else 1.0,
        chaps_times=times,
        payments=s.payments * kept if count else simple.mean_payments,
        daily_log_sd=s.daily_log_sd if count else 0.0,
    )


def map_world(reserve_share: float, net_owed: float) -> World:
    """CHAPS-like in everything but reserves and balance."""
    return replace(
        mixed_world([True] * len(FEATURES)),
        reserve_share=reserve_share,
        shock_log_sd=plan()["map"]["shock_log_sd"],
        net_owed=net_owed,
    )


def draw_mixed_day(w: World, seed: int, index: int) -> Day:
    """Two worlds share every random draw that both use, so their days differ only by design."""
    s = chaps.settings()["main"]
    counts = _stream(seed, index, "count")
    busy = math.exp(w.daily_log_sd * counts.standard_normal() - w.daily_log_sd**2 / 2)
    count = int(counts.poisson(w.payments * busy))

    even = _stream(seed, index, "sizes").random(count)
    if w.chaps_sizes:
        curve = chaps_curve()
        sizes = curve.draw(even, s.smallest) / curve.mean(s.smallest)
    else:
        sd = load(runner.ROOT / "scenarios" / "base.toml").amount_log_sd
        sizes = Curve(-(sd**2) / 2, sd, math.inf, math.inf).draw(even)
    amounts = np.maximum(1, np.rint(UNIT * sizes)).astype(np.int64).tolist()

    even = np.sort(_stream(seed, index, "times").random(count))
    if w.chaps_times:
        marks = np.linspace(0, s.day_seconds, len(s.submitted))
        at = np.interp(100 * even, (0.0, *s.submitted), (0.0, *marks))
    else:
        at = s.day_seconds * even
    times = np.minimum(at.astype(np.int64), s.day_seconds - 1).tolist()

    banks = len(w.bank_shares)
    shares = np.array(w.bank_shares)
    shocks = _stream(seed, index, "shocks").standard_normal(banks)
    sending = shares * np.exp(w.shock_log_sd * shocks)
    receiving = np.array(receiver_weights(w.bank_shares)) if w.even_flows else shares
    picks = _stream(seed, index, "banks").random((count, 2))
    senders = _pick(sending, picks[:, 0])
    receivers = np.empty(count, dtype=np.int64)
    for bank in range(banks):
        others = receiving.copy()
        others[bank] = 0.0
        own = senders == bank
        receivers[own] = _pick(others, picks[own, 1])
    trades = list(zip(senders.tolist(), receivers.tolist(), amounts, strict=True))
    order = _stream(seed, index, "order").permutation(count).tolist()
    trades = balance(trades, banks, w.net_owed, order)

    obligations = tuple(
        Obligation(f"m{index:05d}-p{k:06d}", a, b, amount, time, time, s.day_seconds)
        for k, (time, (a, b, amount)) in enumerate(zip(times, trades, strict=True))
    )
    expected = w.payments * UNIT
    reserves = split(round(w.reserve_share * expected), w.bank_shares)
    deposits = split(round(expected), w.bank_shares)
    for o in obligations:
        deposits[o.sender] += o.amount
    equity = [round(s.equity_share * d) for d in deposits]
    return Day(index, Opening(tuple(reserves), tuple(deposits), tuple(equity)), obligations)


def _pick(weights: np.ndarray, even: np.ndarray) -> np.ndarray:
    cumulative = np.cumsum(weights)
    found: np.ndarray = np.searchsorted(cumulative, even * cumulative[-1], side="right")
    return found


# Changes to a day


def split_day(day: Day, threshold: int) -> Day:
    """Payments over the threshold become equal pieces no larger than it, sent at the same time."""
    pieces = []
    for o in day.obligations:
        n = -(-o.amount // threshold)
        if n == 1:
            pieces.append(o)
        else:
            pieces += [
                replace(o, payment_id=f"{o.payment_id}-{k:04d}", amount=amount)
                for k, amount in enumerate(split(o.amount, [1.0] * n))
            ]
    return replace(day, obligations=tuple(pieces))


def with_reserves(day: Day, multiple: float) -> Day:
    held = tuple(round(multiple * r) for r in day.opening.reserves)
    return replace(day, opening=replace(day.opening, reserves=held))


# The lowest delay possible
#
# Every pound's wait counts the same, so once payments can be split at will only the flow between
# each pair of banks matters. The best flows over the whole day are then a linear program.


@dataclass(frozen=True, slots=True)
class Flows:
    """`due[k, p]` is what pair p has sent to be paid by decision k, in millions."""

    pairs: tuple[tuple[int, int], ...]
    due: np.ndarray
    reserves: np.ndarray
    seconds: np.ndarray  # from each decision to the next, and none after the last
    possible: float  # value x seconds that would be waited if nothing settled


def flows(day: Day, times: Sequence[int], cutoff: int) -> Flows:
    pairs = tuple(sorted({(o.sender, o.receiver) for o in day.obligations}))
    place = {pair: p for p, pair in enumerate(pairs)}
    due = np.zeros((len(times), len(pairs)))
    possible = 0
    for o in day.obligations:
        possible += o.amount * (cutoff - o.release_at)
        if o.release_at <= times[-1]:
            first = int(np.searchsorted(times, o.release_at))  # released first, then decided
            due[first, place[o.sender, o.receiver]] += o.amount
    return Flows(
        pairs,
        np.cumsum(due, axis=0) / MILLION,
        np.array(day.opening.reserves) / MILLION,
        np.diff([*times, cutoff]).astype(float),
        possible / MILLION,
    )


def certified(f: Flows, short: np.ndarray, back: np.ndarray, placed: bool) -> float:
    """The most value x seconds that any flows could save, from prices that need not be right.

    `short[k, b]` prices bank b going below zero at decision k, and `back[k, p]` prices pair p's
    total falling after decision k-1. Whatever non-negative prices are given, the answer is a true
    limit (weak duality), so nothing here relies on the solver.
    """
    short, back = np.maximum(short, 0.0), np.maximum(back, 0.0)
    sender, receiver = np.array(f.pairs).T
    after = np.vstack([back[1:], np.zeros(len(f.pairs))])
    worth = f.seconds[:, None] - short[:, sender] + short[:, receiver] + back - after
    per_bank = short.sum(axis=0)
    funding = f.reserves.sum() * per_bank.max() if placed else float(per_bank @ f.reserves)
    return float(funding + (f.due * np.maximum(worth, 0.0)).sum())


def lowest_delay(
    day: Day, times: Sequence[int], cutoff: int, *, placed: bool = False
) -> tuple[float, float]:
    """A delay no policy can beat at these decision times, and the delay the solver reached.

    With `placed`, the same total reserves may be shared among banks in the best way for the day.
    """
    f = flows(day, times, cutoff)
    steps, pairs, banks = len(times), len(f.pairs), len(f.reserves)
    columns = steps * pairs + (banks if placed else 0)
    own = np.arange(steps * pairs).reshape(steps, pairs)
    upper = np.concatenate([f.due.ravel(), np.full(columns - own.size, f.reserves.sum())])
    cost = np.concatenate([np.repeat(f.seconds, pairs), np.zeros(columns - own.size)])

    # One row per bank and decision, then one per pair and decision after the first.
    sender, receiver = np.array(f.pairs).T
    decision = np.repeat(np.arange(steps), pairs)
    rows = [decision * banks + np.tile(sender, steps), decision * banks + np.tile(receiver, steps)]
    cols = [own.ravel(), own.ravel()]
    values = [np.ones(own.size), -np.ones(own.size)]
    first = steps * banks
    later = np.arange((steps - 1) * pairs)
    rows += [first + later, first + later]
    cols += [own[:-1].ravel(), own[1:].ravel()]
    values += [np.ones(later.size), -np.ones(later.size)]
    limits = np.concatenate([np.tile(f.reserves, steps), np.zeros(later.size)])
    if placed:
        limits[:first] = 0.0
        rows.append(np.arange(first))
        cols.append(own.size + np.tile(np.arange(banks), steps))
        values.append(-np.ones(first))
        rows.append(np.full(banks, first + later.size))
        cols.append(own.size + np.arange(banks))
        values.append(np.ones(banks))
        limits = np.append(limits, f.reserves.sum())
    entries = np.concatenate(rows), np.concatenate(cols), np.concatenate(values)
    _, prices, saved = _maximize(cost, upper, limits, entries, "ipm")
    short = prices[:first].reshape(steps, banks)
    back = np.vstack([np.zeros(pairs), prices[first : first + later.size].reshape(-1, pairs)])
    limit = certified(f, short, back, placed)
    return 1 - limit / f.possible, 1 - saved / f.possible


def _maximize(
    cost: np.ndarray,
    upper: np.ndarray,
    limits: np.ndarray,
    entries: tuple[np.ndarray, np.ndarray, np.ndarray],
    solver: str,
) -> tuple[np.ndarray, np.ndarray, float]:
    """The best `cost` with each row at most its limit: the amounts, the rows' prices, the total.

    `entries` holds the row, column and value of everything in the matrix that is not zero.
    """
    rows, cols, values = entries
    order = np.lexsort((cols, rows))
    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_ = len(cost), len(limits)
    lp.sense_ = highspy.ObjSense.kMaximize
    lp.col_cost_, lp.col_lower_, lp.col_upper_ = cost, np.zeros(len(cost)), upper
    lp.row_lower_, lp.row_upper_ = np.full(len(limits), -highspy.kHighsInf), limits
    a = lp.a_matrix_
    a.format_ = highspy.MatrixFormat.kRowwise
    a.num_col_, a.num_row_ = lp.num_col_, lp.num_row_
    a.start_ = np.searchsorted(rows[order], np.arange(len(limits) + 1))
    a.index_, a.value_ = cols[order], values[order]
    h: Any = highspy.Highs()  # type: ignore[no-untyped-call]
    for option, setting in (("output_flag", False), ("threads", 1), ("solver", solver)):
        h.setOptionValue(option, setting)
    if h.passModel(lp) != highspy.HighsStatus.kOk:
        raise RuntimeError("the linear program was refused")
    h.run()
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        raise RuntimeError(f"the linear program ended as {h.getModelStatus()}")
    found = h.getSolution()
    total = float(h.getInfo().objective_function_value)
    return np.array(found.col_value), np.array(found.row_dual), total


def one_at_a_time(day: Day, times: Sequence[int], cutoff: int) -> float:
    """Delay when each decision settles the most value it can, with payments split at will.

    Often many batches settle equally much. This takes the one the solver gives, so it is one such
    policy and not the best of them.
    """
    f = flows(day, times, cutoff)
    paid, held, saved = np.zeros(len(f.pairs)), f.reserves.copy(), 0.0
    sender, receiver = np.array(f.pairs).T
    pair = np.arange(len(f.pairs))
    entries = (
        np.concatenate([sender, receiver]),
        np.concatenate([pair, pair]),
        np.concatenate([np.ones(len(pair)), -np.ones(len(pair))]),
    )
    for due, seconds in zip(f.due, f.seconds, strict=True):
        queued = np.maximum(due - paid, 0.0)
        if queued.any():
            ones, funds = np.ones(len(pair)), np.maximum(held, 0.0)
            sent, _, _ = _maximize(ones, queued, funds, entries, "simplex")
            paid += sent
            np.subtract.at(held, sender, sent)
            np.add.at(held, receiver, sent)
        saved += seconds * float(paid.sum())
    return 1 - saved / f.possible


# What the study runs


@dataclass(frozen=True, slots=True)
class Cell:
    """One day and one thing to do with it.

    `kind` is "simple", "chaps", six digits for a mixed day (1 where a feature is CHAPS-like, in the
    order of FEATURES), or "map" with a level of reserves and of net payers' debt.
    `arm` is a policy, "lowest", "lowest, placed", "one at a time" or "describe".
    """

    kind: str
    seed: int
    day: int
    arm: str
    split: int = 0  # £m on CHAPS-like days, and the same multiple of the mean payment on others
    extra: float = 1.0  # reserves are multiplied by this

    @property
    def key(self) -> str:
        """Includes the settings behind the days, so results made with others are never reused."""
        p = plan()
        behind = p["taper"], p["map"]["shock_log_sd"]
        return f"{self.kind}|{self.seed}|{self.day}|{self.arm}|{self.split}|{self.extra}|{behind}"


@dataclass(frozen=True, slots=True)
class Made:
    day: Day
    times: tuple[int, ...]
    cutoff: int
    mean: float  # expected payment, in the day's units


@cache
def world(kind: str) -> World:
    if kind.startswith("map "):
        reserves, owed = kind.split()[1:]
        return map_world(float(reserves), float(owed))
    if len(kind) != len(FEATURES) or set(kind) - {"0", "1"}:
        raise ValueError(f"unknown kind of day: {kind}")
    return mixed_world([x == "1" for x in kind])


def make(kind: str, seed: int, index: int) -> Made:
    s = chaps.settings()["main"]
    if kind == "simple":
        base = replace(load(runner.ROOT / "scenarios" / "base.toml"), seed=seed)
        day = draw_simple_day(base, index)
        return Made(day, base.decision_times, base.day_seconds, base.mean_amount)
    if kind == "chaps":
        day = draw_chaps_day(seed, index)
        return Made(day, s.decision_times, s.day_seconds, chaps_curve().mean(s.smallest))
    day = draw_mixed_day(world(kind), seed, index)
    return Made(day, s.decision_times, s.day_seconds, UNIT)


def threshold(made: Made, millions: int) -> int:
    """In the day's own units: as large, against the mean payment, as on CHAPS-like days."""
    usual = chaps_curve().mean(chaps.settings()["main"].smallest)
    return round(millions * MILLION * made.mean / usual)


def describe(made: Made) -> dict[str, Any]:
    """Measures of the day itself, before any policy."""
    net = [0] * len(made.day.opening.reserves)
    for o in made.day.obligations:
        net[o.sender] += o.amount
        net[o.receiver] -= o.amount
    amounts = [o.amount for o in made.day.obligations]
    held = made.day.opening.reserves
    return {
        "simulated": len(amounts),
        "simulated_value": sum(amounts),
        "held": sum(held),
        "over_100m": sum(a for a in amounts if a > 100 * MILLION),
        "over_250m": sum(a for a in amounts if a > 250 * MILLION),
        "over_500m": sum(a for a in amounts if a > 500 * MILLION),
        "owed": chaps.owed(net),
        # Whatever is done, a net payer cannot pay more than it holds and receives.
        "unfunded": sum(max(0, n - r) for n, r in zip(net, held, strict=True)),
    }


def run_cell(cell: Cell) -> dict[str, Any]:
    made = make(cell.kind, cell.seed, cell.day)
    label = {"key": cell.key, "kind": cell.kind, "day": cell.day, "arm": cell.arm}
    label |= {"split": cell.split, "extra": cell.extra}
    if cell.arm == "describe":
        published: dict[str, Any] = {}
        if cell.kind == "chaps":  # what Phase 9 compared with published figures
            s = chaps.settings()["main"]
            published = chaps.describe_day(s, draw_payments(s, cell.seed, cell.day), made.day)
        return label | describe(made) | published
    inputs = made.day.fingerprint  # of the day before it is changed, so that arms can be matched
    day, times, cutoff = made.day, made.times, made.cutoff
    if cell.split:
        day = split_day(day, threshold(made, cell.split))
    if cell.extra != 1.0:
        day = with_reserves(day, cell.extra)
    if cell.arm in ("lowest", "lowest, placed"):
        limit, reached = lowest_delay(day, times, cutoff, placed=cell.arm != "lowest")
        if not -1e-9 <= reached - limit < 1e-6:
            raise RuntimeError(f"the limit was not proved: {cell.key}, {limit}, {reached}")
        return label | {"delay": limit, "inputs": inputs}
    if cell.arm == "one at a time":
        return label | {"delay": one_at_a_time(day, times, cutoff), "inputs": inputs}
    policy = runner.Timed(runner.POLICIES[cell.arm][0]())
    run = run_day(day.opening, day.obligations, times, cutoff, policy, audit_every_step=False)
    if run.refusals or any(d.receipt and not d.receipt.accepted for d in run.decisions):
        raise RuntimeError(f"the ledger rejected something: {cell.key}")
    journal, reserves = run.ledger.journal, day.opening.reserves
    return (
        label
        | asdict(measure(journal, reserves, cutoff))
        | {"waited": waiting(journal, reserves, cutoff)["waited"]}
        | runner.solver_counts(run)
        | {"inputs": inputs, "journal": fingerprint(journal)}
        | {"slowest": max(policy.microseconds) / 1e6}
    )


def source_hash() -> str:
    """The code behind the CHAPS-like days, plus this file."""
    return chaps.source_hash() + runner.file_hash(Path(__file__))


def limits_lab(folder: Path, processes: int) -> Lab:
    return Lab(folder, processes, run_cell, source_hash())
