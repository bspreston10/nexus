from copy import deepcopy

import pytest
from helpers import A, B, debt, ledger_with, propose

from gaia.audit import AuditError, audit
from gaia.journal import (
    Account,
    JournalError,
    Kind,
    Line,
    Record,
    State,
    Status,
    dumps,
    loads,
    rebuild,
)


def sample_state() -> State:
    """One payment settled, one queued."""
    ledger = ledger_with((10, 5), [debt("p", A, B, 4), debt("q", B, A, 3)])
    assert ledger.commit(1, propose(ledger, "p")).accepted
    return ledger.state


def test_journal_survives_a_round_trip_and_rebuilds_the_state() -> None:
    ledger = ledger_with((10, 5), [debt("p", A, B, 4), debt("q", B, A, 3)])
    ledger.commit(1, propose(ledger, "p"))
    ledger.close()
    restored = loads(dumps(ledger.journal))
    assert restored == ledger.journal
    assert rebuild(restored) == ledger.state


CASH = Account("bank:0", "reserves")
LOANS = Account("bank:0", "loans")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"lines": (Line(CASH, 1),)}, "does not balance"),
        (
            {"lines": (Line(CASH, 1), Line(Account("bank:1", "reserves"), -1))},
            "does not balance",  # zero overall, but each bank is out
        ),
        ({"transitions": (("p", Status.ELIGIBLE),)}, "cannot go"),
        ({"transitions": (("q", Status.FINAL),)}, "cannot go"),
        ({"transitions": (("q", Status.SETTLED), ("q", Status.SETTLED))}, "twice"),
        ({"time": 0}, "backwards"),
        ({"seq": 99}, "expected"),
    ],
)
def test_bad_records_are_refused_whole(changes: dict[str, object], message: str) -> None:
    state = sample_state()
    before = deepcopy(state)
    good: dict[str, object] = {"seq": state.records, "time": 1, "kind": Kind.SETTLEMENT}
    with pytest.raises(JournalError, match=message):
        state.apply(Record(**(good | changes)))  # type: ignore[arg-type]
    assert state == before


# Each error keeps every entity in balance, so only the cross-checks can see it.
MISPOSTINGS = {
    "reserves differ from the central bank": [(CASH, 1), (LOANS, -1)],
    "reserves created on both sides": [
        (CASH, 1),
        (LOANS, -1),
        (Account("central_bank", "reserve_accounts", "bank:0"), -1),
        (Account("central_bank", "securities"), 1),
    ],
    "claim booked against the wrong bank": [
        (Account("bank:0", "interbank_receivable", "bank:1"), -3),
        (Account("bank:0", "interbank_receivable", "bank:7"), 3),
    ],
    "deposit credited by the bank only": [(Account("bank:0", "deposits"), -1), (LOANS, 1)],
    "pending credit dropped": [(Account("bank:0", "pending_credit"), 1), (LOANS, -1)],
    "both sides of a debt written off": [
        (Account("customer:1", "trade_payable", "customer:0"), 3),
        (Account("customer:1", "goods"), -3),
        (Account("customer:0", "trade_receivable", "customer:1"), -3),
        (Account("customer:0", "sales"), 3),
    ],
    "overdraft": [
        (CASH, -100),
        (LOANS, 100),
        (Account("central_bank", "reserve_accounts", "bank:0"), 100),
        (Account("central_bank", "reserve_accounts", "bank:1"), -100),
    ],
    "one-sided entry": [(CASH, 1)],
}


@pytest.mark.parametrize("name", MISPOSTINGS)
def test_audit_catches_misposting(name: str) -> None:
    state = sample_state()
    audit(state, 2, 15)
    for account, amount in MISPOSTINGS[name]:
        state.balances[account] += amount
    with pytest.raises(AuditError):
        audit(state, 2, 15)


def test_audit_catches_a_payment_marked_paid_without_postings() -> None:
    state = sample_state()
    state.status["q"] = Status.FINAL
    with pytest.raises(AuditError, match="unpaid items"):
        audit(state, 2, 15)
