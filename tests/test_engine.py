import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from helpers import CUTOFF, A, B, GreedyPolicy, debt, opening

from contract import Mode, Obligation, Proposal, Reason, Snapshot
from gaia.economy import draw_day
from gaia.engine import DayRun, Step, run_day
from gaia.journal import Kind, Status, fingerprint
from gaia.scenario import load

BASE = Path(__file__).parent.parent / "scenarios" / "base.toml"
SMALL = replace(load(BASE), banks=5, mean_payments=200)


def run_small(audited: bool = True) -> DayRun:
    day = draw_day(SMALL, 0)
    return run_day(
        day.opening,
        day.obligations,
        SMALL.decision_times,
        SMALL.day_seconds,
        GreedyPolicy(),
        audit_every_step=audited,
    )


def test_events_at_one_instant_run_in_the_fixed_order() -> None:
    late = [debt("b", A, B, 1, at=CUTOFF), debt("a", A, B, 1, at=CUTOFF)]
    run = run_day(opening(5, 0), late, [CUTOFF], CUTOFF, GreedyPolicy())
    journal = run.ledger.journal[1:]
    assert [r.kind for r in journal] == [
        Kind.RECOGNITION,
        Kind.RECOGNITION,
        Kind.RELEASE,
        Kind.RELEASE,
        Kind.SETTLEMENT,
        Kind.FINALITY,
        Kind.CUTOFF,
    ]
    assert [r.transitions[0][0] for r in journal[:4]] == ["a", "b", "a", "b"]


def test_input_order_does_not_change_the_result() -> None:
    day = draw_day(SMALL, 0)
    args = (SMALL.decision_times, SMALL.day_seconds)
    forward = run_day(day.opening, day.obligations, *args, GreedyPolicy())
    backward = run_day(day.opening, day.obligations[::-1], *args, GreedyPolicy())
    assert fingerprint(forward.ledger.journal) == fingerprint(backward.ledger.journal)


def test_policies_see_only_released_unpaid_payments() -> None:
    known = Obligation("known", A, B, 1, recognized_at=0, release_at=50, due_at=CUTOFF)
    policy = GreedyPolicy()
    debts = [known, debt("future", A, B, 1, at=80), debt("too big", A, B, 99, at=10)]
    run_day(opening(5, 0), debts, [20, 60, 90], CUTOFF, policy)
    queues = [[p.payment_id for p in s.queue] for s in policy.seen]
    assert queues == [["too big"], ["too big", "known"], ["too big", "future"]]


def test_rejected_proposals_and_refused_inputs_are_logged_not_applied() -> None:
    class Reckless:
        policy_id = "reckless"

        def propose(self, snapshot: Snapshot) -> Proposal:
            ids = tuple(p.payment_id for p in snapshot.queue)
            return Proposal(snapshot.version, self.policy_id, ids, Mode.SIMULTANEOUS)

    debts = [debt("p", A, B, 50), debt("p", A, B, 1), debt("self", A, A, 1)]
    run = run_day(opening(5, 0), debts, [10, 20], CUTOFF, Reckless())
    assert [d.receipt.reason for d in run.decisions if d.receipt] == [Reason.UNFUNDED] * 2
    assert {(r.step, r.payment_id, r.reason) for r in run.refusals} == {
        (Step.RECOGNIZE, "p", Reason.DUPLICATE),
        (Step.RELEASE, "p", Reason.DUPLICATE),
        (Step.RECOGNIZE, "self", Reason.INVALID),
        (Step.RELEASE, "self", Reason.UNKNOWN),
    }
    assert run.ledger.state.status == {"p": Status.RESIDUAL}
    assert run.ledger.reserves() == (5, 0)


def test_a_full_day_accounts_for_every_payment() -> None:
    run = run_small()
    status = run.ledger.state.status
    assert len(status) == len(draw_day(SMALL, 0).obligations)
    assert set(status.values()) == {Status.FINAL, Status.RESIDUAL}
    assert not run.refusals


def test_replay_is_identical_across_processes_and_audit_settings() -> None:
    code = (
        "from test_engine import run_small; from gaia.journal import fingerprint;"
        "print(fingerprint(run_small(False).ledger.journal))"
    )
    expected = fingerprint(run_small().ledger.journal)
    for hash_seed in ("0", "1"):
        env = os.environ | {"PYTHONHASHSEED": hash_seed, "PYTHONPATH": str(Path(__file__).parent)}
        done = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        assert done.stdout.strip() == expected
