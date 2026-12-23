import json
import tomllib
from dataclasses import replace
from pathlib import Path
from random import Random

import numpy as np
import pytest
from helpers import CUTOFF, A, B, C, debt, opening

from contract import Proposal, Snapshot
from gaia.economy import draw_day
from gaia.engine import run_day
from gaia.journal import Kind, Record, Status, dumps, loads
from gaia.scenario import load
from nexus.lsm import LsmPlus
from nexus.optimizer import Nexus
from study import __main__ as cli
from study import report, runner, stats
from study.metrics import measure
from study.stats import Interval, conclusion, difference, reduction

STUDY = Path(__file__).parent.parent / "scenarios" / "study.toml"
SMALL = replace(load(STUDY.parent / "base.toml"), seed=1, banks=5, mean_payments=150)


def test_metrics_on_a_day_worked_by_hand() -> None:
    debts = [
        debt("p1", A, B, 8, at=0),  # A never has more than 7
        debt("p2", A, B, 4, at=200),  # fits at 300, passing p1
        debt("p3", C, A, 6, at=400),  # settles at 500
        debt("p4", B, C, 90, at=600),  # never settles
    ]
    run = run_day(opening(5, 0, 6), debts, (300, 500, 1000), CUTOFF, LsmPlus())
    m = measure(run.ledger.journal, (5, 0, 6), CUTOFF)
    assert (m.settled_count, m.due_count) == (2, 4)
    assert (m.settled_value, m.due_value) == (10, 108)
    waited = {A: 8 * 1000 + 4 * 100, B: 90 * 400, C: 6 * 100}
    possible = {A: 8 * 1000 + 4 * 800, B: 90 * 400, C: 6 * 600}
    assert m.delay == sum(waited.values()) / sum(possible.values())
    assert m.bank_tail == 1.0  # the worst one of three banks is B, which paid nothing
    assert m.committed == 11
    assert m.drawn == 4 + 0 + 6  # A fell to 1, C to 0
    assert (m.passed_max, m.passed_often) == (1, 0)


def test_metrics_of_empty_and_unsettled_days() -> None:
    empty = measure(
        run_day(opening(5, 5), [], (1000,), CUTOFF, LsmPlus()).ledger.journal, (5, 5), 1
    )
    assert empty.delay is None and empty.bank_tail is None and empty.due_count == 0
    stuck = run_day(opening(0, 0), [debt("p", A, B, 1)], (1000,), CUTOFF, LsmPlus())
    assert measure(stuck.ledger.journal, (0, 0), CUTOFF).delay == 1.0


class Occasional:
    """Settles random payable payments one at a time, so newer ones often overtake."""

    policy_id = "occasional"

    def __init__(self, rng: Random) -> None:
        self.rng = rng

    def propose(self, snapshot: Snapshot) -> Proposal:
        plan = LsmPlus().propose(snapshot)
        ids = tuple(
            p.payment_id
            for p in snapshot.queue
            if snapshot.reserves[p.sender] >= p.amount and self.rng.random() < 0.3
        )[:1]
        return replace(plan, policy_id=self.policy_id, payment_ids=ids)


def slow_metrics(records: tuple[Record, ...], banks: int, cutoff: int) -> dict[str, float]:
    """The same numbers from accounting entries and plain loops, sharing no code with `measure`."""
    terms, start, end = {}, {}, {}
    balance = [0] * banks
    opened: list[int] = []
    lowest: list[int] = []
    for r in records:
        for account, amount in r.lines:
            if account.name == "reserves":
                balance[int(account.entity.removeprefix("bank:"))] += amount
        if r.kind is Kind.OPENING:
            opened, lowest = balance.copy(), balance.copy()
        lowest = [min(a, b) for a, b in zip(lowest, balance, strict=True)]
        if r.obligation:
            terms[r.obligation.payment_id] = r.obligation
        for pid, status in r.transitions:
            if status is Status.ELIGIBLE:
                start[pid] = r.time
            if status is Status.FINAL:
                end[pid] = r.time
    top = bottom = 0
    per_bank = []
    for i in range(banks):
        mine = [o for o in terms.values() if o.sender == i]
        t = sum(o.amount * (end.get(o.payment_id, cutoff) - start[o.payment_id]) for o in mine)
        b = sum(o.amount * (cutoff - start[o.payment_id]) for o in mine)
        top, bottom = top + t, bottom + b
        if b:
            per_bank.append(t / b)
    passed = [
        sum(
            q.sender == p.sender
            and (start[q.payment_id], q.payment_id) > (start[p.payment_id], p.payment_id)
            and q.payment_id in end
            and end[q.payment_id] < end.get(p.payment_id, cutoff + 1)
            for q in terms.values()
        )
        for p in terms.values()
    ]
    return {
        "delay": top / bottom,
        "bank_tail": max(per_bank),
        "drawn": sum(opened) - sum(lowest),
        "passed_max": max(passed),
        "passed_often": sum(n >= 10 for n in passed),
        "settled_value": sum(terms[pid].amount for pid in end),
    }


@pytest.mark.parametrize("index", range(3))
def test_metrics_match_a_separate_calculation_from_the_saved_journal(index: int) -> None:
    day = draw_day(SMALL, index)
    overtaken = 0
    for policy in (LsmPlus(), Nexus(), Occasional(Random(index))):
        run = run_day(
            day.opening,
            day.obligations,
            SMALL.decision_times,
            SMALL.day_seconds,
            policy,
            audit_every_step=False,
        )
        records = loads(dumps(run.ledger.journal))
        m = measure(records, day.opening.reserves, SMALL.day_seconds)
        for name, expected in slow_metrics(records, SMALL.banks, SMALL.day_seconds).items():
            assert getattr(m, name) == pytest.approx(expected, rel=1e-12), name
        overtaken += m.passed_often
    assert overtaken


def test_intervals_cover_the_truth_about_95_percent_of_the_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(stats, "RESAMPLES", 1_500)
    rng = np.random.default_rng(5)
    hits_cut = hits_change = 0
    for _ in range(400):
        base = rng.gamma(4, 0.1, 120)
        better = base * 0.9 + rng.normal(0, 0.05, 120)  # true cut 10%, true change -0.04
        pair = base.tolist(), better.tolist()
        cut, change = reduction(*pair), difference(*pair)
        hits_cut += cut.low <= 0.10 <= cut.high
        hits_change += change.low <= -0.04 <= change.high
    assert 0.92 <= hits_cut / 400 <= 0.98
    assert 0.92 <= hits_change / 400 <= 0.98


def test_reduction_compares_means_and_keeps_days_paired() -> None:
    base = [0.2, 0.4, 0.6]
    cut = reduction(base, [0.1, 0.2, 0.3])
    assert (cut.estimate, cut.low, cut.high) == pytest.approx((0.5, 0.5, 0.5))
    rise = difference(base, [0.3, 0.5, 0.7])
    assert (rise.estimate, rise.low, rise.high) == pytest.approx((0.1, 0.1, 0.1))


@pytest.mark.parametrize(
    ("low", "high", "tail", "expected"),
    [
        (0.051, 0.2, 0.02, "Material improvement"),
        (0.051, 0.2, 0.021, "Delay improved materially, but the bank-tail guardrail failed"),
        (0.05, 0.2, 0.0, "Inconclusive"),
        (-0.05, 0.05, 0.5, "No material difference"),
        (-0.051, 0.0, 0.0, "Inconclusive"),
        (-0.2, -0.051, 0.0, "Material harm"),
        (-0.2, 0.2, 0.0, "Inconclusive"),
    ],
)
def test_the_decision_rule(low: float, high: float, tail: float, expected: str) -> None:
    assert conclusion(Interval((low + high) / 2, low, high), Interval(0, 0, tail)) == expected


def test_share_of_a_gap_closed() -> None:
    halfway = stats.share_closed([0.6, 0.4], [0.5, 0.3], [0.4, 0.2])
    assert (halfway.estimate, halfway.low, halfway.high) == pytest.approx((0.5, 0.5, 0.5))
    past = stats.share_closed([0.6, 0.4], [0.3, 0.1], [0.4, 0.2])
    assert past.estimate == pytest.approx(1.5)


def test_a_study_can_name_its_own_policies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(runner, "_git", lambda *_: "")
    hashed = runner.source_hash()
    monkeypatch.setattr(runner, "source_hash", lambda: hashed)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    arms = ("LSM+", "Swap, smallest", "NEXUS")
    tasks = [runner.Task(SMALL, d, arms) for d in range(2)]
    rows, timing = runner.execute("t", tasks, 2)
    assert [r["policy"] for r in rows] == [*arms, *arms]
    assert timing["decision_seconds"]["base"].keys() == set(arms)
    path = runner.save("t", tasks, rows, timing)
    assert runner.tasks_from(json.loads(path.read_text())) == tasks
    cli.verify("t", 1, 2)
    assert "6 of 6 rows reproduced" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="other settings"):
        runner.execute("t", [replace(tasks[0], arms=arms[:2])], 1)


def test_variants_change_only_what_they_name() -> None:
    raw = tomllib.loads(STUDY.read_text())["variants"]
    base, *variants = runner.scenarios(STUDY).values()
    assert [v.name for v in variants] == list(raw)
    for v in variants:
        assert v != replace(base, name=v.name)
        assert v == replace(base, name=v.name, **raw[v.name])


def test_new_settings_do_what_they_say() -> None:
    base = draw_day(SMALL, 0)
    late = draw_day(replace(SMALL, arrival_skew=2.0), 0)
    assert [(o.sender, o.amount) for o in late.obligations] == [
        (o.sender, o.amount) for o in base.obligations
    ]
    times = [
        o.release_at
        for i in range(9)
        for o in draw_day(replace(SMALL, arrival_skew=2.0), i).obligations
    ]
    assert np.mean(times) == pytest.approx(SMALL.day_seconds * 2 / 3, rel=0.03)
    assert max(times) < SMALL.day_seconds
    even = draw_day(replace(SMALL, reserve_exponent=0.0), 0).opening.reserves
    assert max(even) - min(even) <= 1
    tilted = draw_day(replace(SMALL, reserve_exponent=1.5), 0).opening.reserves
    assert sum(tilted) == sum(base.opening.reserves) == sum(even)
    assert tilted[0] / tilted[3] == pytest.approx(8, rel=1e-6)


def test_a_saved_run_reproduces_and_resumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(runner, "_git", lambda *_: "")
    hashed = runner.source_hash()
    monkeypatch.setattr(runner, "source_hash", lambda: hashed)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    tasks = [runner.Task(replace(SMALL, name=n), d) for n in ("base", "again") for d in range(2)]
    runner.execute("t", tasks[:1], 1)
    saved = tmp_path / "runs" / "t" / "days.jsonl"
    first = saved.read_text()
    saved.write_text(first + first[:50])  # killed halfway through a line
    rows, timing = runner.execute("t", tasks, 2)
    assert saved.read_text().startswith(first)
    assert len(rows) == 4 * len(runner.ARMS)
    path = runner.save("t", tasks, rows, timing)
    assert runner.tasks_from(json.loads(path.read_text())) == tasks
    assert "4 days" not in (text := report.write(path.parent, 0.5).read_text())
    assert "Base case, 2 days" in text

    cli.verify("t", 1, 2)
    assert "20 of 20 rows reproduced" in capsys.readouterr().out
    assert not (tmp_path / "runs" / "t-check").exists()

    # One changed digit is caught even when the manifest vouches for the file.
    good_rows, good_manifest = (path.parent / "days.csv").read_bytes(), path.read_text()
    altered = [r | {"drawn": r["drawn"] + (k == 7)} for k, r in enumerate(rows)]
    runner.save("t", tasks, altered, timing)
    with pytest.raises(SystemExit, match="1 of 20 rows differ"):
        cli.verify("t", 1, 2)
    (path.parent / "days.csv").write_bytes(good_rows)
    path.write_text(good_manifest)

    csv = path.parent / "days.csv"
    csv.write_text(csv.read_text().replace(",LSM,", ",LSM ,", 1))
    with pytest.raises(SystemExit, match="not the file"):
        cli.verify("t", 1, 2)

    changed = [runner.Task(replace(tasks[0].scenario, reserve_share=0.5), 0)]
    with pytest.raises(SystemExit, match="other settings"):
        runner.execute("t", changed, 1)
    monkeypatch.setattr(runner, "source_hash", lambda: "changed")
    with pytest.raises(SystemExit, match="different code"):
        runner.execute("t", tasks, 1)


def test_report_refuses_unmatched_days() -> None:
    row = {"scenario": "base", "day": "0", "inputs": "x"}
    rows = [row | {"policy": p} for p in runner.ARMS]
    report.tabulate(rows)
    with pytest.raises(ValueError, match="same days"):
        report.tabulate([*rows[:-1], rows[-1] | {"inputs": "y"}])
    with pytest.raises(ValueError, match="missing"):
        report.tabulate(rows[:-1])
    with pytest.raises(ValueError, match="twice"):
        report.tabulate([*rows, rows[0]])


def test_variants_are_shown_beside_the_base_case_on_the_same_days() -> None:
    def arms(days: int) -> dict[str, dict[int, dict[str, str]]]:
        return {p: {d: {"delay": str(d)} for d in range(days)} for p in runner.ARMS}

    table = {"base": arms(4), "variant": arms(2)}
    shown = report.like_for_like(table)
    assert list(shown) == ["base", "base, variants' days", "variant"]
    assert shown["base, variants' days"] == arms(2)
    assert report.like_for_like({"base": arms(2), "variant": arms(2)}).keys() == table.keys()


def test_lowest_budget_flags_a_reversal() -> None:
    delays = {"a": 0.5, "b": 0.2, "c": 0.4}
    table = {s: {p: {0: {"delay": str(d)}} for p in runner.ARMS} for s, d in delays.items()}
    shares = {"a": 0.02, "b": 0.04, "c": 0.06}
    assert report.lowest_budgets(table, shares, 0.3)["NEXUS"] == (0.04, True)
    assert report.lowest_budgets(table, shares, 0.4)["NEXUS"] == (0.04, False)
    assert report.lowest_budgets(table, shares, 0.1)["NEXUS"] == (None, False)
