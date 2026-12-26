"""The CHAPS-like days against separate calculations, then the study's steps."""

import json
import math
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from random import Random
from typing import Any

import numpy as np
import pytest
from helpers import CUTOFF, A, B, C, debt, opening
from hypothesis import given
from hypothesis import strategies as st

from gaia import economy
from gaia.engine import run_day
from nexus.lsm import LsmPlus
from nexus.swap import Swap, best_placed
from study import chaps, chaps_study, holding, runner
from study.chaps import (
    Cell,
    Setting,
    balance,
    chaps_lab,
    draw_day,
    draw_payments,
    fit_sizes,
    owed,
    run_cell,
    settings,
    source_hash,
    waiting,
)
from study.reaction import Lab, base
from study.reaction_retest import save_tables

RULE = "Swap, best-placed receiver"
MAIN = settings()["main"]


@pytest.mark.parametrize(
    ("median", "mean", "largest"), [(4586, 1_764_046, 5e9), (4586, 1_764_046, 1e9), (10, 30, 1e3)]
)
def test_the_size_curve_has_the_published_median_and_mean(
    median: float, mean: float, largest: float
) -> None:
    """Checked by adding up the curve in small slices."""
    mu, sd = fit_sizes(median, mean, largest)
    logs = np.linspace(mu - 9 * sd, math.log(largest), 2_000_001)
    logs = (logs[1:] + logs[:-1]) / 2
    weight = np.exp(-(((logs - mu) / sd) ** 2) / 2)
    weight /= weight.sum()
    assert weight[logs <= math.log(median)].sum() == pytest.approx(0.5, abs=1e-5)
    assert (weight * np.exp(logs)).sum() == pytest.approx(mean, rel=1e-4)


def test_an_impossible_size_curve_is_refused() -> None:
    with pytest.raises(ValueError, match="no spread"):
        fit_sizes(10, 900, 1000)


def test_payments_follow_the_settings() -> None:
    days = [draw_payments(MAIN, 1, d) for d in range(40)]
    amounts, times, senders, receivers = (
        np.concatenate([getattr(p, name) for p in days])
        for name in ("amounts", "times", "senders", "receivers")
    )
    assert amounts.min() >= 1 and amounts.max() <= MAIN.largest
    assert times.min() >= 0 and times.max() < MAIN.day_seconds
    assert all((np.diff(p.times) >= 0).all() for p in days)
    assert np.median(amounts) == pytest.approx(4586, rel=0.02)

    # Arrivals follow the published curve at every mark but the first, which is an instant.
    for k, percent in list(enumerate(MAIN.submitted))[1:]:
        assert 100 * (times < k * 1200).mean() == pytest.approx(percent, abs=0.1)
    assert 100 * (times == 0).mean() == pytest.approx(1.7, abs=0.1)

    # Each bank receives the share it sends, and each pair pays as much in both directions.
    shares = np.array(MAIN.bank_shares) / sum(MAIN.bank_shares)
    assert (senders != receivers).all()
    flows = np.zeros((14, 14))
    np.add.at(flows, (senders, receivers), 1 / len(senders))
    assert flows.sum(axis=1) == pytest.approx(shares, abs=0.001)
    assert flows.sum(axis=0) == pytest.approx(shares, abs=0.001)
    assert flows == pytest.approx(flows.T, abs=0.001)
    # Leaving out one pair's flow, the choice of receiver does not depend on the sender.
    assert flows[2, 0] / flows[2, 1] == pytest.approx(flows[5, 0] / flows[5, 1], rel=0.03)
    # Size has nothing to do with the sender or the time.
    logs = np.log(amounts)
    assert abs(np.corrcoef(logs, times)[0, 1]) < 0.002
    assert abs(np.corrcoef(logs, senders)[0, 1]) < 0.002


def test_receiver_weights_worked_by_hand() -> None:
    # Three banks sending 40%, 40% and 20%: each large one sends the other 30% and the
    # small one 10%, and the small one sends 10% to each. That takes weights of 3 : 3 : 1.
    w = chaps.receiver_weights((4.0, 4.0, 2.0))
    assert [x / w[2] for x in w] == pytest.approx([3, 3, 1])
    with pytest.raises(ValueError, match="half"):
        chaps.receiver_weights((5.0, 3.0, 2.0))


def test_sizes_over_the_limit_are_drawn_again() -> None:
    """With a low limit, many are over it. They must not pile up at the limit itself."""
    low = replace(MAIN, median=10_000.0, mean=20_000.0, largest=100_000)
    amounts = draw_payments(low, 1, 0).amounts
    assert amounts.max() <= 100_000
    assert 0 < (amounts > 99_000).mean() < 0.01
    assert amounts.mean() == pytest.approx(20_000, rel=0.01)


def test_each_source_of_randomness_has_its_own_stream() -> None:
    used = list(chaps.STREAMS.values())
    assert len(set(used)) == len(used)
    assert min(used) > len(economy.STREAMS)  # the next one after those is the urgency stream


def test_busy_days_come_as_often_as_set() -> None:
    small = replace(MAIN, payments=1000.0, daily_log_sd=0.3)
    counts = [len(draw_payments(small, 1, d).amounts) for d in range(3000)]
    assert np.mean(counts) == pytest.approx(1000, rel=0.02)
    # Poisson luck adds 1/1000 to the squared spread.
    assert np.std(counts) / 1000 == pytest.approx(math.sqrt(math.exp(0.09) - 1 + 0.001), rel=0.05)


def test_balancing_a_case_worked_by_hand() -> None:
    trades = [(A, B, 5), (A, C, 4), (A, B, 1), (B, C, 2)]
    # A owes 10 net and C is owed 6. Turning the 5 leaves B owing 6 and C owed 6.
    assert balance(trades, 3, 0.5, [0, 1, 2, 3]) == [(B, A, 5), *trades[1:]]
    # The limit is 3. Next the 4 would add to A's surplus over C's, so it stays; so does the 1,
    # and the 2 goes, leaving B owing 2 and C owed 2.
    assert balance(trades, 3, 0.25, [0, 1, 2, 3]) == [(B, A, 5), (A, C, 4), (A, B, 1), (C, B, 2)]
    assert balance(trades, 3, 1.0, [0, 1, 2, 3]) == trades


@given(
    st.lists(st.tuples(st.integers(0, 3), st.integers(1, 3), st.integers(1, 1000)), min_size=1),
    st.floats(0, 0.6),
    st.randoms(use_true_random=False),
)
def test_balancing_changes_only_who_pays_whom(
    raw: list[tuple[int, int, int]], limit: float, random: Random
) -> None:
    trades = [(a, (a + step) % 4, amount) for a, step, amount in raw]
    order = random.sample(range(len(trades)), len(trades))
    after = balance(trades, 4, limit, order)

    def net(rows: Sequence[tuple[int, int, int]]) -> list[int]:
        return [
            sum(x for s, _, x in rows if s == b) - sum(x for _, r, x in rows if r == b)
            for b in range(4)
        ]

    assert all(
        new in (old, (old[1], old[0], old[2])) for old, new in zip(trades, after, strict=True)
    )
    assert owed(net(after)) <= owed(net(trades))
    if owed(net(trades)) <= limit * sum(x for *_, x in trades):
        assert after == trades
    if owed(net(after)) > limit * sum(x for *_, x in trades):
        # It gave up only because no single reversal brings the banks closer.
        for k, (s, r, x) in enumerate(after):
            other = net([*after[:k], (r, s, x), *after[k + 1 :]])
            assert sum(map(abs, other)) >= sum(map(abs, net(after)))


def test_a_day_keeps_the_large_payments_and_balances_the_banks() -> None:
    p, day = draw_payments(MAIN, 1, 0), draw_day(MAIN, 1, 0)
    large = [k for k, amount in enumerate(p.amounts) if amount >= 10_000_000]
    assert [o.payment_id for o in day.obligations] == [f"c00000-p{k:06d}" for k in large]
    turned, net = 0, [0] * 14
    for k, o in zip(large, day.obligations, strict=True):
        assert (o.amount, o.release_at) == (p.amounts[k], p.times[k])
        assert (o.recognized_at, o.due_at) == (o.release_at, 37_200)
        assert {o.sender, o.receiver} == {p.senders[k], p.receivers[k]}
        turned += o.sender != p.senders[k]
        net[o.sender] += o.amount
        net[o.receiver] -= o.amount
    assert turned > 0
    assert owed(net) <= 0.03 * sum(o.amount for o in day.obligations)

    average = 210_482 * 1_764_046
    assert sum(day.opening.reserves) == round(0.06 * average)
    for held, share in zip(day.opening.reserves, MAIN.bank_shares, strict=True):
        assert held == pytest.approx(0.06 * average * share / sum(MAIN.bank_shares), abs=1)
    for bank, deposits in enumerate(day.opening.deposits):
        assert deposits >= sum(o.amount for o in day.obligations if o.sender == bank)
    assert draw_day(MAIN, 1, 0) == day
    assert draw_day(MAIN, 1, 1) != day and draw_day(MAIN, 2, 0) != day


def test_each_variation_changes_one_thing() -> None:
    every = {name: draw_day(s, 1, 0) for name, s in settings().items()}
    main = every["main"]
    for name in ("reserves 4%", "reserves 9%"):
        assert every[name].obligations == main.obligations
        assert every[name].opening != main.opening

    def amounts(name: str) -> dict[str, tuple[int, int]]:
        return {o.payment_id: (o.amount, o.release_at) for o in every[name].obligations}

    for name in ("net payers owe 1.5%", "no balancing", "V1's 20 banks"):
        assert amounts(name) == amounts("main")
    more = amounts("payments from £3m")
    assert len(more) > 2 * len(main.obligations)
    assert {k: v for k, v in more.items() if v[0] >= 10_000_000} == amounts("main")
    assert max(o.amount for o in every["largest payment £1bn"].obligations) <= 1_000_000_000
    p = draw_payments(MAIN, 1, 0)
    raw = [(p.senders[int(o.payment_id[-6:])]) for o in every["no balancing"].obligations]
    assert [o.sender for o in every["no balancing"].obligations] == raw


def test_waiting_worked_by_hand() -> None:
    debts = [
        debt("small", A, B, 6, at=100),  # settles at 300
        debt("giant", B, A, 20, at=200),  # more than B's 5, and B never has 20
        debt("lucky", B, A, 11, at=250),  # more than B's 5, but offset by the 6 at 300
        debt("limit", B, A, 5, at=900),  # exactly B's 5, so not a giant. B has none left
    ]
    run = run_day(opening(10, 5), debts, (300, CUTOFF), CUTOFF, LsmPlus())
    assert waiting(run.ledger.journal, (10, 5), CUTOFF) == {
        "waited": 6 * 200 + 20 * 800 + 11 * 50 + 5 * 100,
        "giants": 2,
        "giant_value": 31,
        "giant_waited": 20 * 800 + 11 * 50,
    }


def test_a_row_matches_a_separate_calculation() -> None:
    s = settings()["reserves 4%"]
    day = draw_day(s, 1, 2)
    times = (*range(120, 37_200, 120), 37_200)
    run = run_day(day.opening, day.obligations, times, 37_200, Swap(best_placed))
    paid = {
        pid: d.time
        for d in run.decisions
        if d.receipt is not None
        for pid in d.proposal.payment_ids
    }
    row = run_cell(Cell(s, 1, 2, RULE))
    waited = sum(
        o.amount * (paid.get(o.payment_id, 37_200) - o.release_at) for o in day.obligations
    )
    possible = sum(o.amount * (37_200 - o.release_at) for o in day.obligations)
    assert row["waited"] == waited
    assert row["delay"] == waited / possible
    assert row["settled_value"] == sum(o.amount for o in day.obligations if o.payment_id in paid)
    assert (row["variant"], row["day"], row["policy"]) == ("reserves 4%", 2, RULE)
    assert row["decisions"] == 310


def test_the_description_matches_a_separate_calculation() -> None:
    p, day = draw_payments(MAIN, 1, 3), draw_day(MAIN, 1, 3)
    amounts = p.amounts.tolist()
    row = run_cell(Cell(MAIN, 1, 3))
    assert (row["payments"], row["value"]) == (len(amounts), sum(amounts))
    assert row["median"] == sorted(amounts)[len(amounts) // 2] or len(amounts) % 2 == 0
    assert row["under_10k"] == sum(a < 10_000 for a in amounts)
    assert row["up_to_1m"] == sum(a <= 1_000_000 for a in amounts)
    assert row["value_over_1m"] == sum(a for a in amounts if a > 1_000_000)
    assert row["kept_value"] == sum(o.amount for o in day.obligations)
    assert [int(x) for x in row["sent"].split()] == [
        sum(o.amount for o in day.obligations if o.sender == b) for b in range(14)
    ]
    submitted = np.cumsum([int(x) for x in row["submitted"].split()])
    assert submitted.tolist() == [
        sum(o.amount for o in day.obligations if o.release_at <= 1200 * k) for k in range(32)
    ]


def test_the_plan_matches_the_approved_one() -> None:
    p, s = chaps.plan(), settings()
    assert (MAIN.largest, MAIN.smallest) == (5_000_000_000, 10_000_000)
    assert (MAIN.reserve_share, MAIN.net_owed) == (0.06, 0.03)
    assert len(MAIN.decision_times) == 310 and MAIN.decision_times[-1] == 37_200
    assert MAIN.payments * MAIN.mean == pytest.approx(371.3e9, rel=1e-4)
    assert [b.reserve_share for b in s.values()] == [0.06, 0.04, 0.09, 0.06, 0.06, 0.06, 0.06, 0.06]
    assert len(s["V1's 20 banks"].bank_shares) == 20
    for rank, share in enumerate(s["V1's 20 banks"].bank_shares, 1):
        assert share == pytest.approx(1 / rank, abs=1e-6)
    d, t = p["development"], p["test"]
    assert (d["seed"], d["first_day"], d["days"], d["choice_days"]) == (1, 9100, 200, 40)
    assert (t["first_day"], t["days"], t["fewer_days"]) == (10000, 200, {"payments from £3m": 20})
    # No earlier phase used these days with this seed.
    assert chaps_study.test_seed() == base().seed != 1
    used = holding.plan()["test"]
    assert t["first_day"] >= used["first_day"] + used["check_days"]


# The study's steps, on a few days


def small_plan() -> dict[str, Any]:
    return {
        "development": {"seed": 1, "first_day": 0, "days": 3, "choice_days": 2},
        "test": {"first_day": 5, "days": 3, "fewer_days": {"reserves 4%": 2}, "rule": RULE},
    }


@pytest.fixture
def lab(tmp_path: Path) -> Iterator[Lab]:
    with chaps_lab(tmp_path / "lab", 2) as made:
        yield made


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    ready = source_hash()
    two = {name: settings()[name] for name in ("main", "reserves 4%")}
    for module in (chaps, chaps_study):
        monkeypatch.setattr(module, "source_hash", lambda: ready)
    monkeypatch.setattr(chaps_study, "plan", small_plan)
    monkeypatch.setattr(chaps_study, "settings", lambda: two)
    for name in ("RESULTS", "DEVELOPMENT", "CHECK"):
        monkeypatch.setattr(chaps_study, name, tmp_path / name)
    return tmp_path


def test_the_whole_test_and_its_repeat(
    small: Path, lab: Lab, capsys: pytest.CaptureFixture[str]
) -> None:
    days, features = chaps_study.run_test(lab)
    assert [(r["variant"], r["day"], r["policy"]) for r in days] == [
        (v, d, p)
        for v, count in (("main", 3), ("reserves 4%", 2))
        for d in range(5, 5 + count)
        for p in ("LSM+", RULE, "NEXUS")
    ]
    assert [f["day"] for f in features] == [5, 6, 7]
    about = {"plan": small_plan()}
    save_tables(small / "RESULTS", (days, features), chaps.source_hash(), about)
    longest = chaps_study.slowest(lab)
    (small / "RESULTS" / "timing.json").write_text(json.dumps(longest))
    text = chaps_study.write_test().read_text()

    def total(variant: str, policy: str, name: str) -> float:
        return float(sum(r[name] for r in days if (r["variant"], r["policy"]) == (variant, policy)))

    for variant in ("main", "reserves 4%"):
        ratio = total(variant, "NEXUS", "delay") / total(variant, RULE, "delay")
        row = next(x for x in text.splitlines() if x.startswith(f"| {variant} | ") and "(" in x)
        assert row.split(" | ")[3].startswith(f"{100 * (1 - ratio):+.1f}% (")
        minutes = total(variant, RULE, "waited") / total(variant, RULE, "due_value") / 60
        assert f" | {minutes:.1f} | " in row
        giants = total(variant, RULE, "giant_waited") / total(variant, RULE, "waited")
        assert f"{100 * giants:.1f}%" in text.split("## Giant payments")[1].split("## The")[0]
    assert "Do the test days look real?" in text

    chaps_study.verify(2)
    printed = capsys.readouterr().out
    assert "days.csv: 15 rows reproduced" in printed and "checks.csv: 3 rows" in printed
    altered = [r | {"waited": 1} if k == 7 else r for k, r in enumerate(days)]
    save_tables(small / "RESULTS", (altered, features), chaps.source_hash(), about)
    with pytest.raises(SystemExit, match="1 of 15 rows differ"):
        chaps_study.verify(2)


def good_features() -> list[dict[str, str]]:
    """Two days that meet every target exactly."""
    submitted = np.diff([0.0, *MAIN.submitted]).tolist()
    return [
        {
            "payments": "1000",
            "value": str(1000 * MAIN.mean * scale),
            "median": "4586",
            "under_10k": "560",
            "up_to_1m": "940",
            "value_over_1m": str(970 * MAIN.mean * scale),
            "sent": " ".join(str(x) for x in MAIN.bank_shares),
            "submitted": " ".join(map(str, submitted)),
        }
        for scale in (1 - 0.135, 1 + 0.135)
    ]


def waits(minutes: float) -> dict[int, dict[str, str]]:
    return {0: {"waited": str(int(6000 * minutes)), "due_value": "100"}}


@pytest.mark.parametrize(
    ("position", "low", "high"),
    [
        (0, {"up_to_1m": "919"}, {"up_to_1m": "961"}),
        (1, {"value_over_1m": str(959 * MAIN.mean)}, {"value_over_1m": str(981 * MAIN.mean)}),
        (2, {"under_10k": "519"}, {"under_10k": "601"}),
        (4, {"median": "4350"}, {"median": "4820"}),
        (7, {"sent": "73 6 7 7 7 " + "0 " * 9}, {"sent": "76 3 4 3 4 4 3 3 " + "0 " * 6}),
    ],
)
def test_a_check_fails_on_either_side(
    position: int, low: dict[str, str], high: dict[str, str]
) -> None:
    good = chaps_study.checks(MAIN, good_features(), waits(27))
    assert [c.passed for c in good] == [True] * 9
    for change in (low, high):
        found = chaps_study.checks(MAIN, [f | change for f in good_features()], waits(27))
        assert not found[position].passed


def test_the_other_checks_fail_when_they_should() -> None:
    def failed(
        change: Callable[[int, dict[str, str]], dict[str, str]], minutes: float
    ) -> list[int]:
        features = [change(k, f) for k, f in enumerate(good_features())]
        found = chaps_study.checks(MAIN, features, waits(minutes))
        return [k for k, c in enumerate(found) if not c.passed]

    assert failed(lambda _, f: f | {"payments": "900"}, 27) == [0, 2, 3]
    assert failed(lambda _, f: f | {"payments": "1060"}, 27) == [0, 3]
    level = str(1000 * MAIN.mean)
    assert failed(lambda _, f: f | {"value": level}, 27) == [5]
    late = np.diff([0.0, *(x - 2.1 if x == 57.7 else x for x in MAIN.submitted)])
    assert failed(lambda _, f: f | {"submitted": " ".join(map(str, late))}, 27) == [6]
    assert failed(lambda _, f: f, 9.9) == failed(lambda _, f: f, 45.1) == [8]


def test_choosing_the_rule(small: Path, lab: Lab, monkeypatch: pytest.MonkeyPatch) -> None:
    fails = [chaps_study.Check("x", "1", 0.0, 1.0, 2.0, str)]
    monkeypatch.setattr(chaps_study, "checks", lambda *_: fails)
    with pytest.raises(SystemExit, match="a check failed"):
        chaps_study.run_development(lab, True)
    assert not (small / "DEVELOPMENT").exists()
    chaps_study.run_development(lab, False)
    assert "| x | 1 | 0.0 | 1.0 to 2.0 | NO |" in chaps_study.write_development().read_text()

    monkeypatch.setattr(chaps_study, "checks", lambda *_: [replace(fails[0], found=1.5)])
    chaps_study.run_development(lab, True)
    saved = runner.read_rows(small / "DEVELOPMENT" / "days.csv")
    delays = {
        p: sum(float(r["delay"]) for r in saved if r["policy"] == p) for p in chaps_study.RULES
    }
    assert [r["policy"] for r in saved] == [
        *["LSM+"] * 3,
        *(p for p in chaps_study.RULES for _ in range(2)),
    ]
    best = min(delays, key=lambda p: delays[p])
    text = chaps_study.write_development().read_text()
    assert f"**Lowest mean delay: {best}.**" in text


def test_unsafe_inputs_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chaps_study, "plan", lambda: {"test": {}})
    with pytest.raises(SystemExit, match="no rule"):
        chaps_study.rule()
    row = {"day": "0", "inputs": "a"}
    with pytest.raises(ValueError, match="twice"):
        chaps_study.by_policy([row | {"policy": "x"}] * 2)
    with pytest.raises(ValueError, match="same days"):
        chaps_study.same_days({"x": {0: row}, "y": {0: row | {"inputs": "b"}}})


def test_saved_results_are_not_reused_for_other_settings() -> None:
    keys = {Cell(s, 1, 0, RULE).key for s in settings().values()}
    keys |= {Cell(replace(MAIN, daily_log_sd=0.2), 1, 0, RULE).key, Cell(MAIN, 1, 0).key}
    assert len(keys) == len(settings()) + 2


def test_a_setting_is_complete() -> None:
    with pytest.raises(TypeError):
        Setting(name="x")  # type: ignore[call-arg]
