"""The corrected days, the mixed days, splitting and the lowest delay, against separate working."""

import itertools
import math
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest
from helpers import CUTOFF, A, B, C, debt, opening
from hypothesis import given, settings
from hypothesis import strategies as st
from ortools.linear_solver import pywraplp  # type: ignore[import-untyped]

from contract import Obligation
from gaia.economy import Day
from gaia.engine import run_day
from gaia.ledger import Opening
from nexus.optimizer import Nexus
from nexus.swap import Swap, best_placed
from study import chaps, chaps_study, limits, limits_study, runner
from study.limits import (
    FEATURES,
    Cell,
    Curve,
    certified,
    draw_chaps_day,
    draw_mixed_day,
    fit_curve,
    flows,
    limits_lab,
    lowest_delay,
    make,
    map_world,
    mixed_world,
    one_at_a_time,
    run_cell,
    split_day,
    threshold,
    with_reserves,
)
from study.limits_study import MIXTURES, pair_effects, reserves_needed, shapley_weights, shares
from study.reaction import Lab
from study.reaction_retest import save_tables

RULE = "Swap, best-placed receiver"
MAIN = chaps.settings()["main"]


# Payment sizes


def test_the_tapered_curve_has_the_published_median_and_mean() -> None:
    """Checked by adding up the curve in small slices."""
    c = fit_curve(4586, 1_764_046, 5e9, 5e8)
    logs = np.linspace(c.log_mean - 9 * c.log_sd, math.log(5e9), 1_000_001)
    logs = (logs[1:] + logs[:-1]) / 2
    weight = np.exp(-(((logs - c.log_mean) / c.log_sd) ** 2) / 2) * np.exp(-np.exp(logs) / 5e8)
    weight /= weight.sum()
    assert weight[logs <= math.log(4586)].sum() == pytest.approx(0.5, abs=1e-4)
    assert (weight * np.exp(logs)).sum() == pytest.approx(1_764_046, rel=1e-4)
    value = weight * np.exp(logs)
    large = logs >= math.log(1e7)
    assert c.share_above(1e7) == pytest.approx(weight[large].sum(), rel=1e-3)
    assert c.mean(1e7) == pytest.approx(value[large].sum() / weight[large].sum(), rel=1e-3)


def test_with_no_taper_the_curve_is_phase_nines() -> None:
    c = fit_curve(4586, 1_764_046, 5e9, math.inf)
    assert (c.log_mean, c.log_sd) == pytest.approx(chaps.fit_sizes(4586, 1_764_046, 5e9), rel=1e-4)
    with pytest.raises(ValueError, match="no spread"):
        fit_curve(10, 900, 1000, math.inf)


def test_drawn_sizes_follow_the_curve() -> None:
    c = Curve(2.0, 1.0, 100.0, 30.0)
    drawn = c.draw((np.arange(200_000) + 0.5) / 200_000)
    assert drawn.max() <= 100 and drawn.mean() == pytest.approx(c.mean(), rel=1e-3)
    assert (drawn > 20).mean() == pytest.approx(c.share_above(20), abs=1e-3)
    large = c.draw((np.arange(200_000) + 0.5) / 200_000, 20.0)
    assert large.min() >= 20 * (1 - 1e-12)
    assert large.mean() == pytest.approx(drawn[drawn > 20].mean(), rel=1e-3)


# Corrected CHAPS-like days


def test_only_the_sizes_are_corrected() -> None:
    old, new = chaps.draw_payments(MAIN, 1, 0), limits.draw_payments(MAIN, 1, 0)
    for name in ("times", "senders", "receivers"):
        assert (getattr(old, name) == getattr(new, name)).all()
    assert len(old.amounts) == len(new.amounts)
    assert abs(np.corrcoef(np.log(old.amounts), np.log(new.amounts))[0, 1]) < 0.01
    amounts = np.concatenate([limits.draw_payments(MAIN, 1, d).amounts for d in range(12)])
    curve = limits.chaps_curve()
    assert (amounts >= 10_000_000).mean() == pytest.approx(curve.share_above(1e7), rel=0.03)
    assert np.median(amounts) == pytest.approx(4586, rel=0.02)
    for size, real in zip((1e8, 2.5e8, 5e8), limits.plan()["tail_shares"], strict=True):
        assert amounts[amounts > size].sum() / amounts.sum() == pytest.approx(real, abs=0.05)

    day = draw_chaps_day(1, 0)
    kept = np.flatnonzero(new.amounts >= MAIN.smallest)
    assert [o.amount for o in day.obligations] == new.amounts[kept].tolist()
    assert day.opening.reserves == chaps.draw_day(MAIN, 1, 0).opening.reserves


# Mixed days


def levels(**on: bool) -> list[bool]:
    return [on.get(name, False) for name in FEATURES]


def test_each_feature_changes_only_itself() -> None:
    simple = mixed_world(levels())
    own = {
        "sizes": {"chaps_sizes"},
        "banks": {"bank_shares"},
        "reserves": {"reserve_share"},
        "balance": {"shock_log_sd", "even_flows", "net_owed"},
        "times": {"chaps_times"},
        "count": {"payments", "daily_log_sd"},
    }
    for name in FEATURES:
        other = mixed_world(levels(**{name: True}))
        changed = {f for f in simple.__slots__ if getattr(other, f) != getattr(simple, f)}
        assert changed == own[name]

    def day(**on: bool) -> Day:
        return draw_mixed_day(mixed_world(levels(**on)), 1, 0)

    def parts(d: Day) -> dict[str, list[Any]]:
        return {
            "sizes": [o.amount for o in d.obligations],
            "times": [o.release_at for o in d.obligations],
            "who": [(o.sender, o.receiver) for o in d.obligations],
            "reserves": list(d.opening.reserves),
        }

    before = parts(day())
    for name, moved in (
        ("sizes", {"sizes"}),
        ("times", {"times"}),
        ("reserves", {"reserves"}),
        ("banks", {"who", "reserves"}),
        ("balance", {"who"}),
    ):
        after = parts(day(**{name: True}))
        assert {k for k in before if after[k] != before[k]} == moved, name
    # Larger payments stay larger: both curves read the same draws.
    after = parts(day(sizes=True))
    ranks = [np.argsort(np.argsort(x["sizes"])) for x in (before, after)]
    assert np.corrcoef(ranks[0], ranks[1])[0, 1] > 0.999


def test_receivers_follow_the_balance_feature() -> None:
    """Before any payment is reversed: balanced banks receive what they send, on average."""
    for on in (False, True):
        w = replace(mixed_world(levels(balance=on, banks=True)), net_owed=1.0, shock_log_sd=0.0)
        sent, received = np.zeros(14), np.zeros(14)
        for d in range(40):
            for o in draw_mixed_day(w, 1, d).obligations:
                assert o.sender != o.receiver
                sent[o.sender] += 1
                received[o.receiver] += 1
        size = np.array(MAIN.bank_shares) / sum(MAIN.bank_shares)
        by_size = [sum(size[a] * size[b] / (1 - size[a]) for a in range(14) if a != b)
                   for b in range(14)]  # fmt: skip
        assert sent / sent.sum() == pytest.approx(size, abs=0.006)
        assert received / received.sum() == pytest.approx(size if on else by_size, abs=0.006)
    assert abs(size[0] - by_size[0]) > 0.02  # so the two cannot be confused


def summary(days: Sequence[Day], cutoff: int) -> dict[str, float]:
    amounts = np.array([o.amount for d in days for o in d.obligations], dtype=float)
    times = np.array([o.release_at for d in days for o in d.obligations]) / cutoff
    owed, value, top = 0, 0, 0
    for d in days:
        net = [0] * len(d.opening.reserves)
        for o in d.obligations:
            net[o.sender] += o.amount
            net[o.receiver] -= o.amount
            top += o.amount * (o.sender < 4)
            value += o.amount
        owed += chaps.owed(net)
    return {
        "count": len(amounts) / len(days),
        "banks": len(days[0].opening.reserves),
        "reserves": sum(sum(d.opening.reserves) for d in days) / value,
        "spread of sizes": float(np.std(np.log(amounts))),
        "middling size": float(np.median(amounts) / amounts.mean()),
        "half arrived by": float(np.median(times)),
        "owed": owed / value,
        "sent by the first four": top / value,
    }


@pytest.mark.parametrize(("kind", "ends"), [("simple", False), ("chaps", True)])
def test_the_ends_of_the_mixture_match_the_existing_days(kind: str, ends: bool) -> None:
    """The two are separate code and separate draws, so they agree only on average."""
    count = 30
    original = [make(kind, 1, d) for d in range(count)]
    mixed = [draw_mixed_day(mixed_world([ends] * 6), 2, d) for d in range(count)]
    a = summary([m.day for m in original], original[0].cutoff)
    b = summary(mixed, MAIN.day_seconds)
    assert a["banks"] == b["banks"]
    for name in a:
        wide = {"owed": 0.12, "reserves": 0.08, "count": 0.08, "middling size": 0.08}
        assert b[name] == pytest.approx(a[name], rel=wide.get(name, 0.06)), name


def test_the_map_sets_reserves_and_balance() -> None:
    for reserves, owed in ((0.02, 0.25), (0.12, 0.015)):
        w = map_world(reserves, owed)
        found = summary([draw_mixed_day(w, 1, d) for d in range(10)], MAIN.day_seconds)
        assert found["reserves"] == pytest.approx(reserves, rel=0.12)
        assert found["owed"] <= owed
        assert found["owed"] == pytest.approx(owed, rel=0.1)


def test_streams_and_days_are_new() -> None:
    used = [*limits.STREAMS.values()]
    assert len(set(used)) == len(used) and min(used) > max(chaps.STREAMS.values())
    d = limits.plan()["development"]
    c = chaps.plan()
    assert d["first_day"] >= c["test"]["first_day"] + c["test"]["days"]


# Splitting and reserves


def as_day(reserves: Sequence[int], debts: Sequence[Obligation]) -> Day:
    return Day(0, opening(*reserves), tuple(debts))


def test_splitting_worked_by_hand() -> None:
    debts = [debt("a", A, B, 190, at=5), debt("b", B, A, 100, at=6), debt("c", A, C, 201)]
    day = split_day(as_day((10, 10, 10), debts), 100)
    assert [(o.payment_id, o.amount) for o in day.obligations] == [
        ("a-0000", 95), ("a-0001", 95), ("b", 100), ("c-0000", 67), ("c-0001", 67), ("c-0002", 67),
    ]  # fmt: skip
    first = day.obligations[0]
    assert (first.sender, first.receiver, first.release_at, first.due_at) == (A, B, 5, CUTOFF)
    assert split_day(as_day((10, 10, 10), debts), 201).obligations == tuple(debts)


@given(st.integers(1, 10**12), st.integers(1, 10**12))
def test_pieces_add_up_and_fit(amount: int, limit: int) -> None:
    limit = max(limit, amount // 300 + 1)
    pieces = [
        o.amount for o in split_day(as_day((1, 1), [debt("a", A, B, amount)]), limit).obligations
    ]
    assert sum(pieces) == amount
    assert max(pieces) <= limit and max(pieces) - min(pieces) <= 1
    assert len(pieces) == math.ceil(amount / limit)


def test_thresholds_keep_their_size_against_the_mean_payment() -> None:
    usual = limits.chaps_curve().mean(MAIN.smallest)
    assert threshold(make("chaps", 1, 0), 100) == 100_000_000
    assert threshold(make("simple", 1, 0), 100) == round(1e8 * 1e8 / usual)
    assert threshold(make("111111", 1, 0), 50) == round(5e7 * 1e8 / usual)


def test_extra_reserves() -> None:
    day = as_day((10, 7), [debt("a", A, B, 3)])
    more = with_reserves(day, 1.5)
    assert more.opening.reserves == (15, 10)
    assert (more.opening.deposits, more.obligations) == (day.opening.deposits, day.obligations)


# The lowest delay


TIMES = (300, 600, CUTOFF)


def delay_of(day: Day, at: Sequence[int | None]) -> float:
    waited = sum(
        o.amount * ((CUTOFF if t is None else t) - o.release_at)
        for o, t in zip(day.obligations, at, strict=True)
    )
    return waited / sum(o.amount * (CUTOFF - o.release_at) for o in day.obligations)


def test_the_lowest_delay_worked_by_hand() -> None:
    # A holds 10 and owes 30, all of it at 0. B owes A 8 from 400. By 300 A can send 10. By 600 B
    # sends its 8 and A sends 8 more. The other 12 never settle.
    day = as_day((10, 0), [debt("big", A, B, 30), debt("back", B, A, 8, at=400)])
    expected = (10 * 300 + 8 * 600 + 12 * 1000 + 8 * 200) / (30 * 1000 + 8 * 600)
    limit, reached = lowest_delay(day, TIMES, CUTOFF)
    assert limit == pytest.approx(expected) and reached == pytest.approx(expected)
    assert one_at_a_time(day, TIMES, CUTOFF) == pytest.approx(expected)

    # The same 10 in B's hands is worth less to begin with, so ideal placement finds A's.
    wrong = as_day((0, 10), day.obligations)
    assert lowest_delay(wrong, TIMES, CUTOFF)[0] > expected + 0.1
    assert lowest_delay(wrong, TIMES, CUTOFF, placed=True)[0] == pytest.approx(expected)


def test_looking_ahead_can_beat_the_best_batch_each_time() -> None:
    # A holds 10 and owes 10 to both B and C. Paying B settles 20 at once, because B can pass it on.
    # Paying C settles only 10, but from 400 C's money can pass through three more payments.
    debts = [
        debt("b", A, B, 10),
        debt("b on", B, 6, 10),
        debt("c", A, C, 10),
        *(debt(f"{k} on", k, k + 1, 10, at=400) for k in (2, 3, 4)),
    ]
    day = as_day((10, 0, 0, 0, 0, 0, 0), debts)
    possible = 30 * 1000 + 30 * 600
    greedy = 1 - 20 * 700 / possible
    ahead = 1 - (10 * 700 + 30 * 400) / possible
    assert one_at_a_time(day, TIMES, CUTOFF) == pytest.approx(greedy)
    assert lowest_delay(day, TIMES, CUTOFF)[0] == pytest.approx(ahead)


def random_day(random: Random, banks: int, count: int) -> Day:
    debts = []
    for k in range(count):
        a, b = random.sample(range(banks), 2)
        debts.append(
            debt(f"p{k}", a, b, random.randint(1, 20), at=random.choice((0, 300, 301, 700)))
        )
    return as_day([random.randint(0, 15) for _ in range(banks)], debts)


def every_schedule(day: Day) -> Iterator[tuple[int | None, ...]]:
    """Every way to settle whole payments at the decision times that keeps every bank at or above
    zero after each decision.
    """
    options = [[t for t in TIMES if t >= o.release_at] + [None] for o in day.obligations]
    for at in itertools.product(*options):
        held, fine = list(day.opening.reserves), True
        for t in TIMES:
            for o, when in zip(day.obligations, at, strict=True):
                if when == t:
                    held[o.sender] -= o.amount
                    held[o.receiver] += o.amount
            fine = fine and min(held) >= 0
        if fine:
            yield at


@settings(max_examples=150, deadline=None)
@given(st.randoms(use_true_random=False))
def test_no_schedule_of_whole_payments_beats_the_limit(random: Random) -> None:
    day = random_day(random, 3, random.randint(1, 6))
    best = min(delay_of(day, at) for at in every_schedule(day))
    limit, reached = lowest_delay(day, TIMES, CUTOFF)
    ideal, _ = lowest_delay(day, TIMES, CUTOFF, placed=True)
    assert limit <= best + 1e-9
    assert reached == pytest.approx(limit, abs=1e-7)
    assert ideal <= limit + 1e-9
    assert limit - 1e-9 <= one_at_a_time(day, TIMES, CUTOFF)


def other_solver(day: Day, times: Sequence[int], cutoff: int, placed: bool) -> float:
    """The same question put to Google's GLOP, written out payment by payment, not pair by pair."""
    solver = pywraplp.Solver.CreateSolver("GLOP")
    banks = range(len(day.opening.reserves))
    total = sum(day.opening.reserves)
    held = [solver.NumVar(0, total, "") if placed else r for r in day.opening.reserves]
    if placed:
        solver.Add(sum(held) <= total)
    paid = [
        [solver.NumVar(0, o.amount if t >= o.release_at else 0, "") for t in times]
        for o in day.obligations
    ]
    for o, x in zip(day.obligations, paid, strict=True):
        solver.Add(sum(x) <= o.amount)
    for k in range(len(times)):
        for b in banks:
            net = [
                (1 if o.sender == b else -1) * y
                for o, x in zip(day.obligations, paid, strict=True)
                if b in (o.sender, o.receiver)
                for y in x[: k + 1]
            ]
            if net:
                solver.Add(sum(net) <= held[b])
    saved = [y * (cutoff - t) for x in paid for y, t in zip(x, times, strict=True)]
    solver.Maximize(sum(saved))
    assert solver.Solve() == pywraplp.Solver.OPTIMAL
    possible = sum(o.amount * (cutoff - o.release_at) for o in day.obligations)
    return 1 - float(solver.Objective().Value()) / possible


@pytest.mark.parametrize("seed", range(25))
@pytest.mark.parametrize("placed", [False, True])
def test_a_second_solver_agrees(seed: int, placed: bool) -> None:
    day = random_day(Random(seed), 5, 40)
    limit, _ = lowest_delay(day, TIMES, CUTOFF, placed=placed)
    assert limit == pytest.approx(other_solver(day, TIMES, CUTOFF, placed), abs=1e-6)


@pytest.mark.parametrize("placed", [False, True])
def test_any_prices_give_a_true_limit(placed: bool) -> None:
    """The certificate must hold whatever the solver returns, or it proves nothing."""
    rng = np.random.default_rng(0)
    for seed in range(40):
        day = random_day(Random(seed), 3, 8)
        f = flows(day, TIMES, CUTOFF)
        _, reached = lowest_delay(day, TIMES, CUTOFF, placed=placed)
        for scale in (0.0, 100.0, 1000.0):
            short = scale * rng.normal(size=(3, 3))
            back = scale * rng.normal(size=(3, len(f.pairs)))
            assert 1 - certified(f, short, back, placed) / f.possible <= reached + 1e-9


def test_negative_prices_prove_nothing_and_are_ignored() -> None:
    # A holds more than it owes, so its 4 settle at 300 and save 700 seconds each. Taken at face
    # value, a negative price would "prove" that less than that can be saved.
    day = as_day((10, 0), [debt("a", A, B, 4)])
    f = flows(day, TIMES, CUTOFF)
    truth = 4 * 700 / 1e6
    zero = np.zeros((3, 2))
    assert certified(f, zero, np.zeros((3, 1)), False) == pytest.approx(truth)
    assert certified(f, zero - 5, np.zeros((3, 1)), False) == pytest.approx(truth)
    falling = np.array([[0.0], [-5.0], [-9.0]])
    assert certified(f, zero, falling, False) == pytest.approx(truth)


def test_money_received_is_there_for_the_next_decision() -> None:
    day = as_day((10, 0, 0), [debt("a", A, B, 10), debt("b", B, C, 10, at=400)])
    expected = 1 - (10 * 700 + 10 * 400) / (10 * 1000 + 10 * 600)
    assert one_at_a_time(day, TIMES, CUTOFF) == pytest.approx(expected)
    assert lowest_delay(day, TIMES, CUTOFF)[0] == pytest.approx(expected)


def test_policies_never_beat_the_limit_on_real_sized_days() -> None:
    made = make("111111", 1, 3)
    day = replace(made.day, obligations=made.day.obligations[::4])
    limit, _ = lowest_delay(day, made.times, made.cutoff)
    whole = one_at_a_time(day, made.times, made.cutoff)
    assert limit <= whole
    for policy in (Swap(best_placed), Nexus()):
        run = run_day(
            day.opening, day.obligations, made.times, made.cutoff, policy, audit_every_step=False
        )
        paid = {i: d.time for d in run.decisions if d.receipt for i in d.proposal.payment_ids}
        waited = sum(
            o.amount * (paid.get(o.payment_id, made.cutoff) - o.release_at) for o in day.obligations
        )
        possible = sum(o.amount * (made.cutoff - o.release_at) for o in day.obligations)
        assert waited / possible >= limit


# Rows


def test_a_day_is_described_from_its_payments() -> None:
    debts = [
        debt("a", A, B, 600_000_000),
        debt("b", B, C, 100_000_000),
        debt("c", C, A, 240_000_000),
        debt("d", B, C, 260_000_000),
    ]
    held = Opening((50_000_000, 10, 0), (10**9,) * 3, (0,) * 3)
    made = limits.Made(Day(0, held, tuple(debts)), TIMES, CUTOFF, 1.0)
    assert limits.describe(made) == {
        "simulated": 4,
        "simulated_value": 1_200_000_000,
        "held": 50_000_010,
        "over_100m": 1_100_000_000,
        "over_250m": 860_000_000,
        "over_500m": 600_000_000,
        "owed": 360_000_000,  # A's, the only net payer
        "unfunded": 310_000_000,
    }


def test_rows_say_what_was_done() -> None:
    plain = run_cell(Cell("010100", 1, 0, RULE))
    pieces = run_cell(Cell("010100", 1, 0, RULE, 100))
    richer = run_cell(Cell("010100", 1, 0, RULE, 0, 2.0))
    limit = run_cell(Cell("010100", 1, 0, "lowest"))
    ideal = run_cell(Cell("010100", 1, 0, "lowest, placed"))
    assert ideal["delay"] < 0.9 * limit["delay"]
    assert plain["inputs"] == pieces["inputs"] == richer["inputs"] == limit["inputs"]
    assert pieces["due_count"] > plain["due_count"]
    assert pieces["due_value"] == plain["due_value"]
    assert richer["committed"] == pytest.approx(2 * plain["committed"], abs=20)
    assert limit["delay"] < pieces["delay"] < plain["delay"] and richer["delay"] < plain["delay"]
    with pytest.raises(ValueError, match="unknown kind"):
        make("0101", 1, 0)
    cells = [
        Cell("010100", 1, 0, RULE), Cell("010101", 1, 0, RULE), Cell("010100", 2, 0, RULE),
        Cell("010100", 1, 1, RULE), Cell("010100", 1, 0, "NEXUS"), Cell("010100", 1, 0, RULE, 50),
        Cell("010100", 1, 0, RULE, 0, 1.5),
    ]  # fmt: skip
    assert len({c.key for c in cells}) == len(cells)


def test_an_unproved_limit_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    for pair in ((0.1, 0.2), (0.2, 0.1)):
        monkeypatch.setattr(limits, "lowest_delay", lambda *_, pair=pair, **__: pair)
        with pytest.raises(RuntimeError, match="not proved"):
            run_cell(Cell("010100", 1, 0, "lowest"))


# Shares


def every_order(value: dict[tuple[int, ...], float], n: int) -> list[float]:
    """Straight from the definition: average each feature's step over every order."""
    totals = [0.0] * n
    for order in itertools.permutations(range(n)):
        now = [0] * n
        for j in order:
            before = value[tuple(now)]
            now[j] = 1
            totals[j] += value[tuple(now)] - before
    return [t / math.factorial(n) for t in totals]


def test_shares_match_every_order_of_change() -> None:
    random = Random(0)
    for n in (2, 4, 6):
        value = {x: random.random() for x in itertools.product((0, 1), repeat=n)}
        found = shapley_weights(n) @ np.array(list(value.values()))
        assert found == pytest.approx(every_order(value, n))
        assert found.sum() == pytest.approx(value[(1,) * n] - value[(0,) * n])


def test_shares_of_a_made_up_case() -> None:
    """The rule's delay is always 1. The cut starts at 20 points. Sizes take 8, times add 1, and
    reserves with balance take 6 only together, so each gets 3.
    """

    def cut(x: str) -> float:
        on = {name: x[k] == "1" for k, name in enumerate(FEATURES)}
        both = on["reserves"] and on["balance"]
        return 0.20 - 0.08 * on["sizes"] + 0.01 * on["times"] - 0.06 * both

    noise = np.random.default_rng(1).normal(0, 0.002, size=(64, 30))
    cuts = np.array([cut(x) for x in MIXTURES])
    policy = 1 - cuts[:, None] + noise - noise.mean(axis=1, keepdims=True)
    found = shares(np.ones((64, 30)), policy)
    expected = {"sizes": -0.08, "reserves": -0.03, "balance": -0.03, "times": 0.01}
    for name, i in zip(FEATURES, found.each, strict=True):
        assert i.estimate == pytest.approx(expected.get(name, 0.0), abs=1e-9)
        assert i.low < i.estimate < i.high < i.low + 0.004
    assert (found.start.estimate, found.end.estimate) == pytest.approx((0.20, 0.07))
    assert found.total.estimate == pytest.approx(-0.13)
    verdicts = [limits_study.share_verdict(i) for i in found.each]
    assert verdicts[:4] == ["Material", "Not material", "Material", "Material"]
    pairs = pair_effects(cuts)
    assert pairs[0][:2] == ("reserves", "balance") and pairs[0][2] == pytest.approx(-0.06)
    assert all(abs(x) < 1e-9 for *_, x in pairs[1:])


def test_the_shares_intervals_cover_together() -> None:
    """In repeated made-up studies, all six are covered about as often as claimed."""
    rng = np.random.default_rng(5)
    hits, tries = 0, 120
    truth = shapley_weights(6) @ np.zeros(64)
    for _ in range(tries):
        found = shares(np.ones((64, 50)), 1 + rng.normal(0, 0.1, size=(64, 50)), 0.90)
        hits += all(i.low <= t <= i.high for i, t in zip(found.each, truth, strict=True))
    assert 0.80 <= hits / tries <= 0.97


def test_reserves_needed_reads_between_the_points() -> None:
    tried = {1.0: 0.50, 1.1: 0.40, 1.2: 0.36}
    assert reserves_needed(0.45, tried) == pytest.approx(1.05)
    assert reserves_needed(0.36, tried) == pytest.approx(1.2)
    assert reserves_needed(0.50, tried) == 1.0
    assert reserves_needed(0.35, tried) is None


# The study, on a few days


def small_plan() -> dict[str, Any]:
    full = limits.plan()
    full["splitting"] = {"thresholds": [100, 50], "extra_reserves": [1.5]}
    full["map"] |= {"reserves": [0.09, 0.12], "net_owed": [0.015]}
    full["development"] |= {"first_day": 0, "days": 3, "choice_days": 2, "trial_days": 2}
    full["test"] = {
        "first_day": 5, "days": 3, "slow_days": 2, "rule": RULE,
        "mix_first_day": 8, "mix_days": 2, "map_days": 2,
    }  # fmt: skip
    return full


SMALL = ("010100", "010101", "011100", "011101")


@pytest.fixture
def lab(tmp_path: Path) -> Iterator[Lab]:
    with limits_lab(tmp_path / "lab", 4) as made:
        yield made


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(limits_study, "plan", small_plan)
    for name in ("DEVELOPMENT", "LIMITS", "MIX", "CHECK"):
        monkeypatch.setattr(limits_study, name, tmp_path / name)
    monkeypatch.setattr(
        limits_study,
        "STEPS",
        {
            "limits": (tmp_path / "LIMITS", limits_study.run_limits),
            "mix": (tmp_path / "MIX", limits_study.run_mix),
        },
    )
    return tmp_path


def test_the_limits_step(small: Path, lab: Lab) -> None:
    # Quick mixed days stand in for the real kinds, which are slow in small pieces.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(limits_study, "KINDS", ("010100", "111100"))
        days, _ = again = limits_study.run_limits(lab)
        assert limits_study.run_limits(lab) == again
    seed = chaps_study.test_seed()
    described = [Cell(k, seed, d, "describe") for k in ("simple", "chaps") for d in range(5, 8)]
    features = limits_study.rows(lab, described)
    names = {"010100": "simple", "111100": "chaps"}
    days = [r | {"kind": names[r["kind"]]} for r in days]
    counts: dict[str, int] = {}
    for r in days:
        if r["kind"] == "chaps":
            name = limits_study.arm_name(runner.as_text(r))
            counts[name] = counts.get(name, 0) + 1
    assert counts == {
        "LSM+": 3, RULE: 3, "NEXUS": 3, f"{RULE}, split at £100m": 3, f"{RULE}, split at £50m": 3,
        "NEXUS, split at £100m": 3, "NEXUS, split at £50m": 2, "one at a time": 3, "lowest": 3,
        "lowest, placed": 3, f"{RULE}, reserves x 1.5": 3,
    }  # fmt: skip
    chaps_rows = [r for r in days if r["kind"] == "chaps"]
    save_tables(small / "LIMITS", (days, features), "x", {"plan": small_plan()})
    text = limits_study.write_limits(small / "LIMITS", RULE).read_text()

    def total(arm: str, split: int = 0) -> float:
        return math.fsum(
            float(r["delay"])
            for r in chaps_rows
            if (r["arm"], r["split"], r["extra"]) == (arm, split, 1.0)
        )

    final = text.split("## Tests 1 and 2")[1]
    assert f"| 1. NEXUS | {100 * (1 - total('NEXUS') / total(RULE)):+.1f}% (" in final
    assert (
        f"| 2. Splitting at £100m | {100 * (1 - total(RULE, 100) / total(RULE)):+.1f}% (" in final
    )
    closed = (total(RULE) - total("NEXUS")) / (total(RULE) - total("lowest"))
    assert f"| NEXUS | {100 * closed:+.1f}% (" in text.split("## CHAPS-like")[1]


def test_the_mix_step(small: Path, lab: Lab) -> None:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(limits_study, "MIXTURES", SMALL)
        days, features = limits_study.run_mix(lab)
    assert len(days) == 4 * 2 * 2 + 2 * 3 * 2 and len(features) == 4 * 2 + 2 * 2
    # Give every mixture a day by copying, then check the report's arithmetic.
    base: dict[Any, runner.Row] = {(r["kind"], r["arm"], r["day"]): r for r in days}
    full: list[runner.Row] = [
        base[SMALL[k % 4], a, d] | {"kind": m}
        for k, m in enumerate(MIXTURES) for a in (RULE, "NEXUS") for d in (8, 9)
    ]  # fmt: skip
    full += [r for r in days if r["kind"].startswith("map")]
    save_tables(small / "MIX", (full, features), "x", {"plan": small_plan()})
    text = limits_study.write_mix().read_text()
    first = [
        math.fsum(r["delay"] for r in full if r["kind"] == MIXTURES[0] and r["arm"] == a)
        for a in (RULE, "NEXUS")
    ]
    assert f"The cut is {100 * (1 - first[1] / first[0]):+.1f}% (" in text
    assert "Net payers owe up to 1.5%" in text


def test_verdicts() -> None:
    from study.stats import Interval

    def split(low: float, high: float, worst: float = 0.0) -> str:
        return limits_study.splitting_verdict(
            Interval(0, low, high), Interval(0, worst - 0.001, worst)
        )

    assert split(0.051, 0.2) == "Splitting helps, even with offsetting"
    assert "guardrail failed" in split(0.051, 0.2, 0.021)
    assert split(-0.05, 0.05) == "Splitting makes no material difference"
    assert split(0.04, 0.2) == split(-0.2, -0.06) == "Inconclusive"
    for low, high, expected in (
        (0.026, 0.1, "Material"), (-0.1, -0.026, "Material"), (-0.025, 0.025, "Not material"),
        (-0.03, 0.01, "Not shown either way"), (0.01, 0.05, "Not shown either way"),
    ):  # fmt: skip
        assert limits_study.share_verdict(Interval(0, low, high)) == expected
    assert pytest.approx(0.98333, abs=1e-4) == limits_study.LEVEL


def test_no_test_day_runs_before_the_freeze(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits_study, "plan", lambda: {})
    with pytest.raises(SystemExit, match="no rule"):
        limits_study.rule()
