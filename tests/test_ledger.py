from typing import cast

import pytest
from helpers import CUTOFF, A, B, C, debt, ledger_with, opening, propose

from contract import Mode, Obligation, Proposal, Reason
from gaia.audit import audit
from gaia.journal import Account, Kind, Status, fingerprint
from gaia.ledger import Ledger, Opening


def nonzero(ledger: Ledger, since: dict[Account, int]) -> dict[Account, int]:
    now = ledger.state.balances
    return {k: now[k] - since.get(k, 0) for k in now if now[k] != since.get(k, 0)}


def test_one_obligation_posts_the_entries_in_the_design_review() -> None:
    ledger = Ledger(opening(10, 0), "test", CUTOFF)
    start = dict(ledger.state.balances)
    alpha, beta, bank_a, bank_b = "customer:0", "customer:1", "bank:0", "bank:1"

    ledger.recognize(debt("p", A, B, 10))
    trade = {
        Account(alpha, "goods"): 10,
        Account(alpha, "trade_payable", beta): -10,
        Account(beta, "trade_receivable", alpha): 10,
        Account(beta, "sales"): -10,
    }
    assert nonzero(ledger, start) == trade

    ledger.release(5, "p", A)
    assert nonzero(ledger, start) == trade | {
        Account(alpha, "payment_in_transit"): 10,
        Account(alpha, "deposit"): -10,
        Account(bank_a, "deposits"): 10,
        Account(bank_a, "interbank_payable", bank_b): -10,
        Account(bank_b, "interbank_receivable", bank_a): 10,
        Account(bank_b, "pending_credit"): -10,
    }
    assert ledger.reserves() == (10, 0), "release must not move reserves"

    assert ledger.commit(6, propose(ledger, "p")).accepted
    assert nonzero(ledger, start) == {
        Account(alpha, "goods"): 10,
        Account(alpha, "deposit"): -10,
        Account(bank_a, "deposits"): 10,
        Account(bank_a, "reserves"): -10,
        Account("central_bank", "reserve_accounts", bank_a): 10,
        Account("central_bank", "reserve_accounts", bank_b): -10,
        Account(bank_b, "reserves"): 10,
        Account(bank_b, "deposits"): -10,
        Account(beta, "deposit"): 10,
        Account(beta, "sales"): -10,
    }
    assert [r.kind for r in ledger.journal[1:]] == [
        Kind.RECOGNITION,
        Kind.RELEASE,
        Kind.SETTLEMENT,
        Kind.FINALITY,
    ]
    assert ledger.state.status["p"] is Status.FINAL


@pytest.mark.parametrize(
    ("c_to_a", "reserves", "simultaneous", "ordered"),
    [
        (10, (0, 0, 0), True, False),
        (9, (0, 0, 0), False, False),  # A is short by 1
        (9, (1, 0, 0), True, False),  # smallest top-up funds the batch, not the sequence
        (9, (9, 0, 0), True, False),
        (9, (10, 0, 0), True, True),
    ],
)
def test_three_bank_example(
    c_to_a: int, reserves: tuple[int, ...], simultaneous: bool, ordered: bool
) -> None:
    debts = [debt("ab", A, B, 10), debt("bc", B, C, 10), debt("ca", C, A, c_to_a)]
    for mode, expected in ((Mode.SIMULTANEOUS, simultaneous), (Mode.ORDERED, ordered)):
        ledger = ledger_with(reserves, debts)
        receipt = ledger.commit(1, propose(ledger, "ab", "bc", "ca", mode=mode))
        assert receipt.accepted is expected
        assert receipt.reason is (None if expected else Reason.UNFUNDED)
        if expected:
            assert ledger.reserves() == (reserves[A] - 10 + c_to_a, reserves[B], 10 - c_to_a)
        else:
            assert ledger.reserves() == reserves


def test_order_matters_only_in_ordered_mode() -> None:
    debts = [debt("ab", A, B, 10), debt("bc", B, C, 10)]
    for ids, ok in ((("ab", "bc"), True), (("bc", "ab"), False)):
        ledger = ledger_with((10, 0, 0), debts)
        assert ledger.commit(1, propose(ledger, *ids, mode=Mode.ORDERED)).accepted is ok


def test_batch_keeps_individual_postings() -> None:
    ledger = ledger_with((0, 0), [debt("ab", A, B, 7), debt("ba", B, A, 7)])
    assert ledger.commit(1, propose(ledger, "ab", "ba")).accepted
    settlement = next(r for r in ledger.journal if r.kind is Kind.SETTLEMENT)
    outflows = [
        line.amount
        for line in settlement.lines
        if line.account.name == "reserves" and line.amount < 0
    ]
    assert outflows == [-7, -7]


def test_every_kind_of_bad_commit_is_rejected_without_effect() -> None:
    ledger = ledger_with((10, 0), [debt("done", A, B, 1), debt("p", A, B, 9), debt("big", A, B, 1)])
    ledger.recognize(debt("unreleased", A, B, 1))
    used = propose(ledger, "done")
    assert ledger.commit(1, used).accepted
    v = ledger.version
    sim = Mode.SIMULTANEOUS
    cases = {
        Reason.STALE: used,  # a replay
        Reason.UNAUTHORIZED: Proposal(v, "someone else", ("p",), sim),
        Reason.INVALID: Proposal(v, "test", ("p",), cast(Mode, "netting")),
        Reason.EMPTY: Proposal(v, "test", (), sim),
        Reason.DUPLICATE: Proposal(v, "test", ("p", "p"), sim),
        Reason.UNKNOWN: Proposal(v, "test", ("p", "ghost"), sim),
        Reason.WRONG_STATUS: Proposal(v, "test", ("p", "unreleased"), sim),
        Reason.UNFUNDED: Proposal(v, "test", ("p", "big"), sim),
    }
    before = fingerprint(ledger.journal), dict(ledger.state.balances), dict(ledger.state.status)
    for reason, proposal in cases.items():
        assert ledger.commit(1, proposal).reason is reason
        after = fingerprint(ledger.journal), dict(ledger.state.balances), dict(ledger.state.status)
        assert after == before
    # Even a replay relabelled with the current version cannot pay twice.
    assert ledger.commit(1, Proposal(v, "test", ("done",), sim)).reason is Reason.WRONG_STATUS
    assert ledger.commit(1, Proposal(v, "test", ("p",), sim)).accepted


def test_any_new_event_makes_a_snapshot_stale() -> None:
    ledger = ledger_with((10, 0), [debt("p", A, B, 1)])
    proposal = propose(ledger, "p")
    ledger.recognize(debt("later", A, B, 1, at=2))
    assert ledger.commit(3, proposal).reason is Reason.STALE


@pytest.mark.parametrize(
    "bad",
    [
        debt("x", A, B, 0),
        debt("x", A, B, -5),
        debt("x", A, A, 5),
        debt("x", A, 9, 5),
        debt("x", -1, B, 5),
        debt("", A, B, 5),
        debt("x", A, B, cast(int, 5.0)),
        Obligation("x", A, B, 5, 10, 5, CUTOFF),  # released before it exists
        Obligation("x", A, B, 5, 0, 0, CUTOFF + 1),  # due after cutoff
    ],
)
def test_invalid_obligations_are_refused(bad: Obligation) -> None:
    ledger = Ledger(opening(10, 10), "test", CUTOFF)
    assert ledger.recognize(bad).reason is Reason.INVALID
    assert ledger.version == 1


def test_duplicate_ids_and_instructions_are_refused() -> None:
    ledger = ledger_with((10, 10), [debt("p", A, B, 5)])
    assert ledger.recognize(debt("p", B, A, 3)).reason is Reason.DUPLICATE
    assert ledger.release(1, "p", A).reason is Reason.DUPLICATE
    assert ledger.release(1, "ghost", A).reason is Reason.UNKNOWN


def test_only_the_paying_bank_can_release() -> None:
    ledger = Ledger(opening(10, 10), "test", CUTOFF)
    ledger.recognize(debt("p", A, B, 5))
    assert ledger.release(1, "p", B).reason is Reason.UNAUTHORIZED
    assert ledger.release(1, "p", A).accepted


def test_cutoff_leaves_residual_claims_on_the_books() -> None:
    ledger = ledger_with((5, 0), [debt("paid", A, B, 5), debt("unpaid", A, B, 7)])
    ledger.recognize(debt("unreleased", B, A, 3))
    ledger.commit(CUTOFF, propose(ledger, "paid"))
    assert ledger.close().accepted
    status = ledger.state.status
    assert status["unpaid"] is status["unreleased"] is Status.RESIDUAL
    assert ledger.state.balances[Account("bank:0", "interbank_payable", "bank:1")] == -7
    audit(ledger.state, 2, 5)
    assert ledger.close().reason is Reason.CLOSED
    assert ledger.recognize(debt("late", A, B, 1, at=CUTOFF)).reason is Reason.CLOSED
    assert ledger.release(CUTOFF, "unreleased", B).reason is Reason.CLOSED
    assert ledger.commit(CUTOFF, propose(ledger, "unpaid")).reason is Reason.CLOSED


def test_time_cannot_run_backwards() -> None:
    ledger = ledger_with((5, 0), [debt("p", A, B, 5, at=10)])
    with pytest.raises(ValueError, match="before the last event"):
        ledger.snapshot(9)


def test_opening_positions_must_be_coherent() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        Opening((100, 0), (10, 10), (0, 0))  # would need negative loans
    with pytest.raises(ValueError, match="matching"):
        Opening((1, 1), (10,), (0, 0))
