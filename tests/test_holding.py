"""Holding back and its cost against separate calculations, then the study's steps."""

import json
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from helpers import CUTOFF, A, B, debt, opening

from gaia.economy import STREAMS, draw_day
from gaia.engine import run_day
from gaia.journal import Kind, fingerprint
from nexus.lsm import LsmPlus
from nexus.swap import Swap, best_placed
from study import holding, holding_study
from study.holding import (
    SHARES,
    Cell,
    Search,
    bank_totals,
    cells_at,
    delay,
    draw_urgency,
    hold_back,
    holding_lab,
    run_cell,
    savings,
    source_hash,
    tail,
)
from study.reaction import GROUPS, Lab, Outcome, Profile, base, expected_value, mover
from study.report import pct

RULE = "Swap, best-placed receiver"
ARMS = (RULE, "LSM+")  # LSM+ stands in for NEXUS, which is slow
LEVEL = (2, 1, 1)


def test_costs_of_a_day_worked_by_hand() -> None:
    debts = [
        debt("urgent", A, B, 6, at=100),  # sent at once, settles at 300
        debt("held", A, B, 4, at=200),  # held until 600, settles at 600
        debt("back", B, A, 2, at=400),  # settles at 600
        debt("never", B, A, 90, at=500),  # B cannot fund it
        debt("after", A, B, 1, at=700),  # would be held, but arrives later: settles at 1000
    ]
    urgency = {"urgent": 900, "held": 249, "back": 500, "never": 250, "after": 0}
    sent = hold_back(debts, urgency, (25, 25), 600)
    assert [o.release_at for o in sent] == [100, 600, 400, 500, 700]
    assert [o.recognized_at for o in sent] == [100, 200, 400, 500, 700]
    run = run_day(opening(12, 1), sent, (300, 600, CUTOFF), CUTOFF, LsmPlus())
    t = bank_totals(run.ledger.journal, urgency, 2, CUTOFF)
    assert t.plain_waited == [6 * 200 + 4 * 400 + 1 * 300, 2 * 200 + 90 * 500]
    assert t.waited == [900 * 6 * 200 + 249 * 4 * 400, 500 * 2 * 200 + 250 * 90 * 500]
    assert t.plain_possible == [6 * 900 + 4 * 800 + 1 * 300, 2 * 600 + 90 * 500]
    assert t.possible == [900 * 6 * 900 + 249 * 4 * 800, 500 * 2 * 600 + 250 * 90 * 500]
    assert t.unpaid == [0, 90]


def test_delay_and_tail_by_hand() -> None:
    waited, possible = [1, 6, 0, 3, *[0] * 16], [10, 10, 0, 4, *[10] * 16]
    assert delay(waited, possible) == 10 / 184
    assert tail(waited, possible) == pytest.approx((0.75 + 0.6) / 2)  # two of twenty banks


@pytest.mark.parametrize("day", range(3))
def test_a_simulated_day_matches_a_separate_calculation(day: int) -> None:
    shares = tuple(int(x) for x in np.random.default_rng(day).choice(SHARES, 20))
    s = replace(base(), seed=1)
    row = run_cell(Cell(RULE, 1, day, shares))
    drawn = draw_day(s, day)
    urgency = draw_urgency(1, day, len(drawn.obligations))
    sent = []
    for o, u in zip(drawn.obligations, urgency, strict=True):
        held = u / 1000 < shares[o.sender] / 100
        sent.append(replace(o, release_at=max(32_400, o.release_at)) if held else o)
    run = run_day(drawn.opening, sent, s.decision_times, s.day_seconds, Swap(best_placed))
    released, paid = {}, {}
    for r in run.ledger.journal:
        for pid, _ in r.transitions:
            if r.kind is Kind.RELEASE:
                released[pid] = r.time
            elif r.kind is Kind.SETTLEMENT:
                paid[pid] = r.time
    assert row["journal"] == fingerprint(run.ledger.journal)
    assert len(released) == len(drawn.obligations)  # none is lost
    waits = [
        (o.sender, o.amount * u, paid.get(o.payment_id, s.day_seconds) - o.release_at)
        for o, u in zip(drawn.obligations, urgency, strict=True)
    ]
    for bank in range(20):
        assert row["waited"][bank] == sum(w * t for b, w, t in waits if b == bank)
    possible = sum(
        o.amount * u * (s.day_seconds - o.release_at)
        for o, u in zip(drawn.obligations, urgency, strict=True)
    )
    assert row["delay"] == pytest.approx(sum(w * t for _, w, t in waits) / possible)
    late = {o.payment_id for o in drawn.obligations if o.release_at > 32_400}
    moved = {o.payment_id for o in drawn.obligations if released[o.payment_id] != o.release_at}
    assert moved
    assert all(released[pid] == 32_400 for pid in moved)
    assert not moved & late


def test_nobody_holding_leaves_the_day_as_it_was() -> None:
    s = replace(base(), seed=1)
    day = draw_day(s, 4)
    run = run_day(day.opening, day.obligations, s.decision_times, s.day_seconds, LsmPlus())
    row = run_cell(Cell("LSM+", 1, 4, (0,) * 20))
    assert row["journal"] == fingerprint(run.ledger.journal)
    assert row["inputs"] == day.fingerprint


def test_urgency_is_evenly_spread_and_unrelated_to_the_rest_of_the_day() -> None:
    drawn = np.array(draw_urgency(1, 0, 100_000))
    assert drawn.min() == 0
    assert drawn.max() == 999
    assert np.histogram(drawn, 10, (0, 1000))[0] == pytest.approx([10_000] * 10, rel=0.05)
    assert draw_urgency(1, 0, 50) != draw_urgency(1, 1, 50)
    assert draw_urgency(1, 0, 50) != draw_urgency(2, 0, 50)
    for stream in range(len(STREAMS)):  # those that draw the rest of the day
        used = np.random.default_rng(np.random.SeedSequence(1, spawn_key=(0, stream)))
        assert draw_urgency(1, 0, 50) != used.integers(0, 1000, 50).tolist()
    day = draw_day(replace(base(), seed=1), 0)
    amounts = np.array([o.amount for o in day.obligations], float)
    urgency = np.array(draw_urgency(1, 0, len(amounts)), float)
    assert abs(np.corrcoef(np.log(amounts), urgency)[0, 1]) < 0.07


def test_each_trial_moves_one_bank_one_step() -> None:
    stay, *trials = cells_at("LSM+", 1, 7, (0, 4, 2))
    assert stay.shares == (0,) * 3 + (75,) * 5 + (25,) * 12
    changed = [
        [(b, c.shares[b]) for b in range(20) if c.shares[b] != stay.shares[b]] for c in trials
    ]
    # Day 7: each group's banks take turns. Nobody can go below 0 or above 75%.
    assert changed == [[(1, 10)], [(5, 50)], [(15, 10)], [(15, 50)]]


def test_savings_match_a_separate_calculation() -> None:
    profile = (0, 4, 2)
    rng = np.random.default_rng(3)
    by_day = {
        d: [{"waited": [int(x) for x in rng.integers(1, 10**15, 20)]} for _ in range(5)]
        for d in range(4)
    }
    found = savings(by_day, profile)
    size = expected_value(base())
    order = [(0, 1), (1, -1), (2, -1), (2, 1)]
    assert [(g, step) for g, options in enumerate(found) for step in options] == order
    for n, (g, step) in enumerate(order, 1):
        banks = [(d, mover(g, d)) for d in by_day]
        stay = sum(by_day[d][0]["waited"][b] / size[b] for d, b in banks)
        moved = sum(by_day[d][n]["waited"][b] / size[b] for d, b in banks)
        assert found[g][step] == pytest.approx((stay - moved) / stay)


@pytest.mark.parametrize(("gain", "end"), [(0.014, 0), (0.016, 2)])
def test_the_search_ignores_only_small_savings(
    gain: float, end: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every bank would save `gain` by holding more, up to position 2."""
    asked = []

    def game(self: Search, policy: str, profile: Profile, days: Sequence[int]) -> object:
        asked.append(days)
        return [{1: gain if k < 2 else -1.0} for k in profile]

    monkeypatch.setattr(Search, "savings", game)
    search = Search.__new__(Search)
    search.plan = holding.plan()["search"]
    assert search.settle("NEXUS", 0).profile == (end,) * 3
    assert {d for days in asked for d in days} == set(range(5000, 5100))
    search.settle(RULE, 0)
    assert asked[-1] == range(5000, 6000)


def test_a_circle_is_settled_only_within_three_percent(monkeypatch: pytest.MonkeyPatch) -> None:
    for gain, end in ((0.029, (0, 0, 0)), (0.031, None)):

        def game(
            self: Search, policy: str, profile: Profile, days: Sequence[int], gain: float = gain
        ) -> object:
            return [{1 if profile[0] == 0 else -1: gain}, {1: -1.0}, {1: -1.0}]

        monkeypatch.setattr(Search, "savings", game)
        search = Search.__new__(Search)
        search.plan = holding.plan()["search"]
        assert search.settle("NEXUS", 0).profile == end


# The study's steps


@pytest.fixture(scope="module")
def lab(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Lab]:
    with holding_lab(tmp_path_factory.mktemp("lab"), 2) as lab:
        yield lab


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    levels = {a: [list(LEVEL)] for a in ARMS}
    test = {"first_day": 0, "days": 2, "check_days": 4, "settled": levels}
    ready = source_hash()
    for module in (holding, holding_study):
        monkeypatch.setattr(module, "source_hash", lambda: ready)
    monkeypatch.setattr(holding_study, "policies", lambda: ARMS)
    monkeypatch.setattr(holding_study, "plan", lambda: {"test": test})
    monkeypatch.setattr(holding_study, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(holding_study, "CHECK", tmp_path / "check")
    return tmp_path


def test_the_whole_test_and_its_repeat(
    small: Path, lab: Lab, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(holding_study, "TOLERANCE", 10)  # so that the test runs to the end
    days, checks = holding_study.run_test(lab)
    order = [(RULE, LEVEL), ("LSM+", LEVEL), (RULE, (0, 0, 0)), ("LSM+", (0, 0, 0))]
    expected = [(p, " ".join(map(str, x)), d) for p, x in order for d in (0, 1)]
    assert [(r["policy"], r["profile"], r["day"]) for r in days] == expected
    holding_study.save(days, checks)
    text = holding_study.write_test().read_text()

    moved = holding_study.each_move(checks)
    seed = base().seed
    for policy, count in ((RULE, 4), ("LSM+", 2)):
        rows = {d: lab.run(cells_at(policy, seed, d, LEVEL)) for d in range(count)}
        wanted = [x for options in savings(rows, LEVEL) for x in options.values()]
        assert [x.estimate for x in moved[policy, LEVEL].values()] == pytest.approx(wanted)
        assert f"| {policy} (25% / 10% / 10%) | {count} | {pct(max(wanted), 2)} |" in text

    def mean_delay(policy: str, profile: Profile) -> float:
        rows = [lab.run(cells_at(policy, seed, d, profile))[0] for d in (0, 1)]
        return float(np.mean([r["delay"] for r in rows]))

    def section(title: str) -> str:
        return text.split(f"## {title}\n")[1].split("## ")[0]

    for title, a, b in (
        ("Does NEXUS still win?", order[0], order[1]),
        ("If nobody held back", order[2], order[3]),
        ("What holding back does under each policy", order[2], order[0]),
        ("What holding back does under each policy", order[3], order[1]),
    ):
        cut = 100 * (1 - mean_delay(*b) / mean_delay(*a))
        assert f"| {cut:+.1f}% (" in section(title)

    holding_study.verify(2)
    assert "checks.csv: 36 rows reproduced" in capsys.readouterr().out
    altered = [r | {"waited_after": 1} if k == 30 else r for k, r in enumerate(checks)]
    holding_study.save(days, altered)
    with pytest.raises(SystemExit, match="1 of 36 rows differ"):
        holding_study.verify(2)


def test_nothing_else_runs_once_the_rule_fails(
    small: Path, lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(holding_study, "TOLERANCE", -10)
    days, checks = holding_study.run_test(lab)
    assert {r["policy"] for r in days + checks} == {RULE}
    assert (len(days), len(checks)) == (2, 24)
    holding_study.save(days, checks)
    text = holding_study.write_test().read_text()
    assert "decision rule: Inconclusive" in text


@pytest.mark.parametrize("loser", [*ARMS, None])
def test_the_verdict_needs_both_to_be_settled(
    small: Path, lab: Lab, monkeypatch: pytest.MonkeyPatch, loser: str | None
) -> None:
    monkeypatch.setattr(holding_study, "TOLERANCE", 10)
    monkeypatch.setattr(holding_study, "conclusion", lambda cut, rise: "Decided")
    holding_study.save(*holding_study.run_test(lab))
    real = holding_study.each_move

    def spoiled(checks: list[dict[str, str]]) -> object:
        found = real(checks)
        for key, by_move in found.items():
            for move, x in by_move.items():
                by_move[move] = replace(x, estimate=11 if key[0] == loser else 0)
        return found

    monkeypatch.setattr(holding_study, "each_move", spoiled)
    text = holding_study.write_test().read_text()
    assert f"decision rule: {'Inconclusive' if loser else 'Decided'}.**" in text


def test_outcomes_that_disagree_are_inconclusive(
    small: Path, lab: Lab, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(holding_study, "TOLERANCE", 10)
    levels = {RULE: [list(LEVEL), [0, 0, 0]], "LSM+": [list(LEVEL)]}
    test = {"first_day": 0, "days": 2, "check_days": 2, "settled": levels}
    monkeypatch.setattr(holding_study, "plan", lambda: {"test": test})
    days, checks = holding_study.run_test(lab)
    # Nobody holding is one of the rule's outcomes, so it is not run a second time.
    assert [r["policy"] for r in days] == [RULE] * 4 + ["LSM+"] * 4
    holding_study.save(days, checks)
    answers = iter(["Yes", "No"])
    monkeypatch.setattr(holding_study, "conclusion", lambda cut, rise: next(answers))
    assert "decision rule: Inconclusive.**" in holding_study.write_test().read_text()


def test_the_search_is_saved_and_reported(small: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    class Fake:
        def __init__(self) -> None:
            self.plan = {"starts": [0, 3]}

        def settle(self, policy: str, start: int) -> object:
            return Outcome((2, 1, 1) if start else None, ((3, 3, 3), (2, 1, 1)))

        def days(self, policy: str) -> range:
            return range(2)

        def savings(self, policy: str, profile: Profile, days: range) -> object:
            return [{1: 0.001}, {1: 0.0123, -1: -0.5}, {1: 0.002}]

    holding_study.settle_both(Fake(), "LSM+")  # type: ignore[arg-type]
    holding_study.settle_both(Fake(), RULE)  # type: ignore[arg-type]
    saved = json.loads((small / "results" / "search.json").read_text())
    assert list(saved) == ["LSM+", RULE]
    assert [f["profile"] for f in saved[RULE]] == [None, [2, 1, 1]]
    text = holding_study.write_search().read_text()
    assert "| LSM+ | 0% | none |" in text
    assert "| LSM+ | 50% | 25% / 10% / 10% | 1.23% | 50% / 50% / 50%; 25% / 10% / 10% |" in text


def test_the_plan_matches_the_approved_one() -> None:
    p = holding.plan()
    assert p["simple_rule"] == RULE
    assert [SHARES[k] for k in p["search"]["starts"]] == [0, 50]
    assert p["search"]["days"] == {RULE: 1000, "NEXUS": 100}
    assert (p["test"]["days"], p["test"]["check_days"]) == (200, 2000)
    assert [len(g) for g in GROUPS] == [3, 5, 12]
