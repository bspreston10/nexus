"""Gate 3: NEXUS against full enumeration, with the solver starved, broken or out of range."""

import json
import os
import subprocess
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path
from random import Random
from typing import Any

import highspy
import pytest
from helpers import A, B, debt, ledger_with
from hypothesis import given, settings
from hypothesis import strategies as st
from markets import Batch, every_payable, payable, random_snapshot, snapshot

from contract import Proposal, QueuedPayment, Reason, Snapshot
from gaia.economy import draw_day
from gaia.engine import run_day
from gaia.scenario import load
from nexus.lsm import LsmPlus
from nexus.optimizer import Nexus, Solve, SolverError

QUEUES = 1_000
SHARDS = 4
# Seconds, with the decision at 1,000. Waits must differ widely or the tie-break is barely tested.
RELEASES = (0, 500, 900, 990, 999, 1000)
BASE = Path(__file__).parent.parent / "scenarios" / "base.toml"


def score(s: Snapshot, batch: Batch) -> tuple[int, int]:
    taken = [p for p in s.queue if p.payment_id in batch]
    return (
        sum(p.amount for p in taken),
        sum(p.amount * (s.time - p.released_at) for p in taken),
    )


def best_score(s: Snapshot) -> tuple[int, int]:
    return max(score(s, b) for b in every_payable(s))


def info(p: Proposal) -> dict[str, int]:
    return {k: v for k, v in p.diagnostics if isinstance(v, int)}


def source(p: Proposal) -> int | str:
    return dict(p.diagnostics)["source"]


def check_honest(s: Snapshot, p: Proposal, best: tuple[int, int]) -> None:
    """True of every answer, however little work was allowed."""
    batch = frozenset(p.payment_ids)
    assert len(batch) == len(p.payment_ids)
    assert payable(s, batch)
    d = info(p)
    assert score(s, batch) == (d["value"], d["waiting"])
    by_rule = frozenset(LsmPlus().propose(s).payment_ids)
    assert score(s, batch) >= score(s, by_rule)
    assert d["lsm_plus_value"] == score(s, by_rule)[0]
    assert d["value_bound"] >= best[0], "the bound hides a better batch"
    if d["value"] == d["value_bound"]:
        assert d["value"] == best[0]
        assert d["waiting_bound"] == -1 or d["waiting_bound"] >= best[1]
        if d["waiting"] == d["waiting_bound"]:
            assert d["waiting"] == best[1]


def check_market(rng: Random) -> Counter[str]:
    s = random_snapshot(rng, most=12, releases=RELEASES)
    best = best_score(s)
    p = Nexus().propose(s)
    check_honest(s, p, best)
    d = info(p)
    assert (d["value"], d["waiting"]) == best
    assert (d["value_bound"], d["waiting_bound"]) == best, "a small queue should be fully proven"

    starved = Nexus(work_limit=0).propose(s)
    check_honest(s, starved, best)
    assert starved.payment_ids == LsmPlus().propose(s).payment_ids
    scraps = Nexus(work_limit=10 ** rng.uniform(-7, -3)).propose(s)
    check_honest(s, scraps, best)
    return Counter(
        {
            f"source {source(p)}": 1,
            "beats LSM+ on value": d["value"] > d["lsm_plus_value"],
            "tie-break decides": sum(score(s, b)[0] == best[0] for b in every_payable(s)) > 1,
            "timed out before a proof": info(scraps)["value"] < info(scraps)["value_bound"],
            "timed out short of the best": info(scraps)["value"] < best[0],
            "timed out with a partial bound": (
                info(scraps)["value"] < info(scraps)["value_bound"] < sum(p.amount for p in s.queue)
            ),
        }
    )


@settings(max_examples=50, deadline=None)
@given(st.randoms(use_true_random=False))
def test_nexus_matches_enumeration(rng: Random) -> None:
    check_market(rng)


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(SHARDS))
def test_gate_3(shard: int) -> None:
    size = QUEUES // SHARDS
    tally: Counter[str] = Counter()
    for seed in range(shard * size, (shard + 1) * size):
        tally += check_market(Random(f"gate3-{seed}"))
    print(f"\nshard {shard}: {size} queues, {dict(tally)}")
    for outcome in ("beats LSM+ on value", "tie-break decides", "timed out before a proof"):
        assert tally[outcome] > size // 20, outcome
    assert tally["timed out with a partial bound"]


SKIP_GAIN = snapshot(  # LSM+ settles 4 + 5; the best is 7 + 3
    (10, 0),
    [QueuedPayment(f"p{a}", A, B, a, k, 1000) for k, a in enumerate((4, 7, 5, 3))],
)


def test_waiting_time_only_breaks_ties_on_value() -> None:
    queue = [
        QueuedPayment("old 6", A, B, 6, 0, 1000),  # waited longest, but settles less
        QueuedPayment("mid 8", A, B, 8, 900, 1000),
        QueuedPayment("new 8", A, B, 8, 999, 1000),
    ]
    assert Nexus().propose(snapshot((8, 0), queue)).payment_ids == ("mid 8",)


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (Solve(None, float("inf"), proven=False, work=1.0), "p4 p5"),  # found nothing
        (Solve((True, False, False, False), 12.0, proven=False, work=1.0), "p4 p5"),  # too little
        (Solve((True, False, True, False), 9.5, proven=False, work=1.0), "p4 p5"),  # same as LSM+
        (Solve((False, True, False, True), 12.0, proven=False, work=1.0), "p7 p3"),  # better
    ],
)
def test_unfinished_solves_fall_back_unless_better(
    monkeypatch: pytest.MonkeyPatch, answer: Solve, expected: str
) -> None:
    monkeypatch.setattr(Nexus, "_solve", lambda *_, **__: answer)
    p = Nexus().propose(SKIP_GAIN)
    assert " ".join(p.payment_ids) == expected
    assert info(p)["value"] < info(p)["value_bound"], "nothing here was proven"


@pytest.mark.parametrize(
    "answer",
    [
        Solve(None, 0.0, proven=True, work=1.0),  # claims there is nothing to find
        Solve((True,) * 4, 19.0, proven=True, work=1.0),  # overdraws bank A
        Solve((True, False, False, False), 4.0, proven=True, work=1.0),  # LSM+ does better
    ],
)
def test_impossible_answers_stop_the_run(monkeypatch: pytest.MonkeyPatch, answer: Solve) -> None:
    monkeypatch.setattr(Nexus, "_solve", lambda *_, **__: answer)
    with pytest.raises(SolverError):
        Nexus().propose(SKIP_GAIN)


KNOWN_ERRORS = json.loads((Path(__file__).parent / "data/ortools_9_15_errors.json").read_text())


@pytest.mark.parametrize("case", KNOWN_ERRORS, ids=lambda c: c["name"])
def test_queues_that_ortools_9_15_got_wrong(case: dict[str, Any]) -> None:
    """Run this before changing the OR-Tools version (decision D-16)."""
    queue = [
        QueuedPayment(f"p{k:03d}", sender, receiver, amount, 0, 1000)
        for k, (sender, receiver, amount) in enumerate(case["payments"])
    ]
    d = info(Nexus().propose(snapshot(tuple(case["reserves"]), queue)))
    assert d["value"] == d["value_bound"] == case["best"]


def test_amounts_too_large_for_the_solver_fall_back() -> None:
    huge = 2**61
    queue = [QueuedPayment(f"p{k}", A, B, huge + k, 0, 1000) for k in range(3)]
    s = snapshot((huge + 1, 0), queue)
    p = Nexus().propose(s)
    assert p.payment_ids == LsmPlus().propose(s).payment_ids == ("p0",)
    assert source(p) == "lsm+"
    assert info(p)["value"] < info(p)["value_bound"]


def test_a_stale_nexus_proposal_is_rejected_then_solved_afresh() -> None:
    ledger = ledger_with((10, 0), [debt("p4", A, B, 4), debt("p7", A, B, 7, at=1)])
    ledger.policy_id = "nexus"
    old = Nexus().propose(ledger.snapshot(5))
    ledger.recognize(debt("p3", A, B, 3, at=5))
    ledger.release(5, "p3", A)
    assert ledger.commit(5, old).reason is Reason.STALE
    assert ledger.reserves() == (10, 0)
    fresh = Nexus().propose(ledger.snapshot(5))
    assert fresh.payment_ids == ("p7", "p3")
    assert ledger.commit(5, fresh).accepted
    assert ledger.commit(5, fresh).reason is Reason.STALE
    assert ledger.reserves() == (0, 10)


DEVELOPMENT = replace(load(BASE), seed=1)  # never the study's own seed (decision D-17)


def decisions(day_index: int, minutes: int, work_limit: float) -> list[Proposal]:
    """The proposals for the first few minutes of a full-size development day."""
    day = draw_day(DEVELOPMENT, day_index)
    end = minutes * 60
    early = [replace(o, due_at=end) for o in day.obligations if o.release_at < end]
    times = [t for t in DEVELOPMENT.decision_times if t <= end]
    run = run_day(day.opening, early, times, end, Nexus(work_limit), audit_every_step=False)
    return [d.proposal for d in run.decisions]


def test_interrupted_solves_repeat_exactly_in_another_process() -> None:
    code = "from test_gate3 import decisions; print(hash(repr(decisions(0, 600, 0.01))))"
    seen = set()
    for _ in range(2):
        env = os.environ | {"PYTHONHASHSEED": "0", "PYTHONPATH": str(Path(__file__).parent)}
        seen.add(
            subprocess.run(
                [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
            ).stdout
        )
    assert len(seen) == 1
    cut_short = [p for p in decisions(0, 600, 0.01) if info(p)["value"] < info(p)["value_bound"]]
    assert cut_short, "the limit was meant to interrupt some solves"


def referee(s: Snapshot) -> tuple[int, bool]:
    """The best value HiGHS can find, and whether it claims a proof. Shares nothing with CP-SAT."""
    scale = 1e4  # HiGHS works in floating point, so keep the numbers moderate
    h: Any = highspy.Highs()  # type: ignore[no-untyped-call]
    for option, setting in (
        ("output_flag", False),
        ("threads", 1),
        ("time_limit", 4.0),
        ("mip_rel_gap", 0.0),
        ("mip_abs_gap", 0.0),
    ):
        h.setOptionValue(option, setting)
    take = [h.addBinary() for _ in s.queue]
    for i, reserves in enumerate(s.reserves):
        terms = [
            (p.amount if p.sender == i else -p.amount) / scale * x
            for p, x in zip(s.queue, take, strict=True)
            if i in (p.sender, p.receiver)
        ]
        if terms:
            h.addConstr(sum(terms) <= reserves / scale)
    h.maximize(sum(p.amount / scale * x for p, x in zip(s.queue, take, strict=True)))
    solution = h.getSolution().col_value
    batch = frozenset(p.payment_id for p, x in zip(s.queue, solution, strict=False) if x > 0.5)
    if not payable(s, batch):  # rounding can break a constraint by a hair
        return 0, False
    proven = h.getModelStatus() == highspy.HighsModelStatus.kOptimal
    return score(s, batch)[0], proven


@pytest.mark.gate
@pytest.mark.parametrize("day_index", range(8))
def test_full_size_days(day_index: int) -> None:
    """Every proof on a full-size day must survive HiGHS. Also reports how many there are."""

    class Recording(Nexus):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[tuple[Snapshot, dict[str, int], float]] = []

        def propose(self, snapshot: Snapshot) -> Proposal:
            began = time.perf_counter()
            p = super().propose(snapshot)
            self.seen.append((snapshot, info(p), time.perf_counter() - began))
            return p

    s, policy = DEVELOPMENT, Recording()
    day = draw_day(s, day_index)
    run = run_day(
        day.opening,
        day.obligations,
        s.decision_times,
        s.day_seconds,
        policy,
        audit_every_step=False,
    )
    assert not [d for d in run.decisions if d.receipt and not d.receipt.accepted]

    tally: Counter[str] = Counter()
    worst_gap = 0.0
    for snap, d, _ in policy.seen:
        found, finished = referee(snap)
        proven = d["value"] == d["value_bound"]
        assert found <= d["value_bound"], "HiGHS found a batch the bound rules out"
        if proven and finished:
            assert found == d["value"]
        worst_gap = max(worst_gap, (d["value_bound"] - d["value"]) / max(1, d["value"]))
        tally["decisions"] += 1
        tally["proven"] += proven
        tally["proven, tie-break too"] += proven and d["waiting"] == d["waiting_bound"]
        tally["proof confirmed by HiGHS"] += proven and finished
        tally["HiGHS found more"] += found > d["value"]
    seconds = sorted(t for *_, t in policy.seen)
    print(
        f"\nday {day_index}: {dict(tally)}, worst gap {worst_gap:.1e}, "
        f"{sum(seconds):.0f} s in total, slowest {seconds[-1]:.1f} s"
    )
