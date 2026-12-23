"""Cases worked out by hand, each settled through the real ledger."""

import ast
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import CUTOFF, A, B, C, debt, ledger_with, opening

from contract import Policy
from gaia.audit import audit
from gaia.economy import draw_day
from gaia.engine import DayRun, rtgs_times, run_day
from gaia.journal import Kind, Status, fingerprint
from gaia.scenario import load
from nexus.fifo import Fifo
from nexus.lsm import Lsm, LsmPlus
from nexus.optimizer import Nexus

ROOT = Path(__file__).parent.parent
SMALL = replace(load(ROOT / "scenarios" / "base.toml"), banks=6, mean_payments=250)
D = 3
CYCLE = [("ab", A, B, 10), ("bc", B, C, 10)]

# name: reserves, payments oldest first, then what FIFO, LSM, LSM+ and NEXUS settle
CASES: dict[str, tuple[tuple[int, ...], list[tuple[str, int, int, int]], str, str, str, str]] = {
    "funded": ((10, 0), [("p", A, B, 10)], "p", "p", "p", "p"),
    "one short": ((9, 0), [("p", A, B, 10)], "", "", "", ""),
    "unfunded head blocks the queue": ((5, 0), [("p", A, B, 8), ("q", A, B, 3)], "", "", "q", "q"),
    "queues retried after each receipt": (
        (0, 0, 10),
        [("ac", A, C, 10), ("ba", B, A, 10), ("cb", C, B, 10)],
        "cb ba ac",
        "ac ba cb",
        "ac ba cb",
        "ac ba cb",
    ),
    "uneven pair": ((6, 0), [("ab", A, B, 10), ("ba", B, A, 4)], "", "ab ba", "ab ba", "ab ba"),
    "cycle of 10s": ((0, 0, 0), [*CYCLE, ("ca", C, A, 10)], "", "ab bc ca", "ab bc ca", "ab bc ca"),
    "cycle short by 1": ((0, 0, 0), [*CYCLE, ("ca", C, A, 9)], "", "", "", ""),
    "cycle topped up by 1": (
        (1, 0, 0),
        [*CYCLE, ("ca", C, A, 9)],
        "",
        "ab bc ca",
        "ab bc ca",
        "ab bc ca",
    ),
    "cycle funded in sequence": (
        (10, 0, 0),
        [*CYCLE, ("ca", C, A, 9)],
        "ab bc ca",
        "ab bc ca",
        "ab bc ca",
        "ab bc ca",
    ),
    "a gain from skipping": (
        (10, 0),
        [("w4", A, B, 4), ("x7", A, B, 7), ("y5", A, B, 5), ("z3", A, B, 3)],
        "w4",
        "w4",
        "w4 y5",
        "x7 z3",
    ),
    "separate groups of banks": (  # A and B offset; C and D are short by 1
        (0, 0, 0, 0),
        [("ab", A, B, 5), ("cd", C, D, 7), ("ba", B, A, 5), ("dc", D, C, 6)],
        "",
        "ab ba",
        "ab ba",
        "ab ba",
    ),
    "adding one back makes room for an older one": (
        (0, 5, 0),
        [("ac", A, C, 5), ("big", B, C, 100), ("ba", B, A, 5)],
        "",
        "",
        "ac ba",
        "ac ba",
    ),
    "equal value, longer wait wins": (
        (5, 0, 0),
        [("big", A, B, 9), ("old", A, B, 5), ("new", A, C, 5)],
        "",
        "",
        "old",
        "old",
    ),
    "older money beats an older payment": (  # 1+4 or 5: same value, but the 5 is older on average
        (5, 0),
        [("p1", A, B, 1), ("p5", A, B, 5), ("p9", A, B, 9), ("p4", A, B, 4)],
        "p1",
        "p1",
        "p1 p4",
        "p5",
    ),
    "empty queue": ((5, 5), [], "", "", "", ""),
}


@pytest.mark.parametrize("name", CASES)
def test_hand_worked(name: str) -> None:
    reserves, payments, *expected = CASES[name]
    debts = [debt(pid, s, r, amount, at=k) for k, (pid, s, r, amount) in enumerate(payments)]
    policies: list[Policy] = [Fifo(), Lsm(), LsmPlus(), Nexus()]
    for policy, settled in zip(policies, expected, strict=True):
        ledger = ledger_with(reserves, debts)
        ledger.policy_id = policy.policy_id
        proposal = policy.propose(ledger.snapshot(CUTOFF))
        assert " ".join(proposal.payment_ids) == settled, policy.policy_id
        if settled:
            assert ledger.commit(CUTOFF, proposal).accepted
        paid = {pid for pid, status in ledger.state.status.items() if status is Status.FINAL}
        assert paid == set(settled.split())
        audit(ledger.state, len(reserves), sum(reserves))


def settled_at(run: DayRun) -> dict[str, int]:
    records = [r for r in run.ledger.journal if r.kind is Kind.SETTLEMENT]
    return {pid: r.time for r in records for pid, _ in r.transitions}


def test_a_blocked_payment_settles_when_the_receipt_arrives() -> None:
    debts = [debt("blocked", A, B, 10, at=100), debt("funding", C, A, 10, at=250)]
    args = (opening(0, 0, 10), debts)
    continuous = run_day(*args, rtgs_times(debts, CUTOFF), CUTOFF, Fifo())
    timetable = run_day(*args, [200, 400], CUTOFF, Fifo())
    batch = run_day(*args, [200, 400], CUTOFF, Lsm())
    assert settled_at(continuous) == {"funding": 250, "blocked": 250}
    assert settled_at(timetable) == settled_at(batch) == {"funding": 400, "blocked": 400}


ARMS: dict[str, tuple[type[Fifo | Lsm | LsmPlus | Nexus], bool]] = {
    "fifo rtgs": (Fifo, True),
    "fifo": (Fifo, False),
    "lsm": (Lsm, False),
    "lsm+": (LsmPlus, False),
    "nexus": (Nexus, False),
}


@pytest.mark.parametrize("arm", ARMS)
def test_full_days_pass_every_ledger_check(arm: str) -> None:
    policy, continuous = ARMS[arm]
    for index in range(3):
        day = draw_day(SMALL, index)
        cutoff = SMALL.day_seconds
        times = rtgs_times(day.obligations, cutoff) if continuous else SMALL.decision_times
        first, second = (
            run_day(day.opening, day.obligations, times, cutoff, policy()) for _ in range(2)
        )
        assert not [d for d in first.decisions if d.receipt and not d.receipt.accepted]
        assert not first.refusals
        assert first.decisions == second.decisions
        assert fingerprint(first.ledger.journal) == fingerprint(second.ledger.journal)


def test_policies_depend_on_the_contract_alone() -> None:
    for package, banned in (("nexus", "gaia"), ("gaia", "nexus"), ("contract", "gaia")):
        for path in (ROOT / "src" / package).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
                if isinstance(node, ast.ImportFrom):
                    names.append(node.module or "")
                assert not [n for n in names if n.split(".")[0] == banned], path
