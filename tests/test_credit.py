"""Borrowing within the day: the accounts, the limits, when banks borrow, and the least credit."""

import itertools
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest
from helpers import CUTOFF, A, B, C, GreedyPolicy, debt, ledger_with, opening, propose
from hypothesis import given, settings
from hypothesis import strategies as st

from contract import Mode, Obligation, Policy, Proposal, Reason, Snapshot
from contract import QueuedPayment as Queued
from gaia.audit import AuditError, audit
from gaia.credit import Credit, lenders
from gaia.economy import Day
from gaia.engine import DayRun, run_day
from gaia.journal import Account, Kind, Status, dumps, fingerprint, loads, rebuild
from gaia.ledger import Ledger, Loan, Opening
from study import chaps_study, credit_study, reaction_retest, runner
from study.credit import (
    DESCRIBE,
    Borrowing,
    Cell,
    borrowing,
    certified_credit,
    credit_for,
    credit_lab,
    least_credit,
    plan,
    run_cell,
)
from study.limits import MILLION, Flows, flows, make
from study.metrics import measure
from study.stats import Interval

RULE = "Swap, best-placed receiver"


def lending_ledger(reserves: tuple[int, ...], limits: tuple[int, ...], *owed: Obligation) -> Ledger:
    ledger = Ledger(opening(*reserves), "test", CUTOFF, limits)
    for d in owed:
        assert ledger.recognize(d).accepted
        assert ledger.release(d.release_at, d.payment_id, d.sender).accepted
    return ledger


def nonzero(ledger: Ledger, since: dict[Account, int]) -> dict[Account, int]:
    now = ledger.state.balances
    return {k: now[k] - since.get(k, 0) for k in now if now[k] != since.get(k, 0)}


def lent_only(ledger: Ledger, since: dict[Account, int]) -> dict[Account, int]:
    names = ("loans_to_banks", "central_bank_borrowing", "interbank_lending", "interbank_borrowing")
    return {k: v for k, v in nonzero(ledger, since).items() if k.name in names}


# The accounts


def test_a_central_bank_loan_creates_reserves_and_a_repayment_removes_them() -> None:
    ledger = lending_ledger((4, 0), (6, 0), debt("p", A, B, 10))
    start = dict(ledger.state.balances)
    assert ledger.pay_on_credit(5, "p", A, (Loan(None, 6),)).accepted
    assert ledger.reserves() == (0, 10)
    assert lent_only(ledger, start) == {
        Account("central_bank", "loans_to_banks", "bank:0"): 6,
        Account("bank:0", "central_bank_borrowing", "central_bank"): -6,
    }
    assert ledger.debts(A) == (Loan(None, 6),)
    assert ledger.state.status["p"] is Status.FINAL
    assert [r.kind for r in ledger.journal[-3:]] == [Kind.LOAN, Kind.SETTLEMENT, Kind.FINALITY]
    audit(ledger.state, 2, 4)

    more = debt("q", B, A, 9, at=6)
    assert ledger.recognize(more).accepted and ledger.release(6, "q", B).accepted
    assert ledger.commit(6, propose(ledger, "q")).accepted
    assert ledger.repay(7, A, Loan(None, 2)).accepted
    assert (ledger.reserves(), ledger.debts(A)) == ((7, 1), (Loan(None, 4),))
    audit(ledger.state, 2, 4)
    assert ledger.repay(8, A, Loan(None, 4)).accepted
    assert (ledger.reserves(), ledger.debts(A)) == ((3, 1), ())
    assert ledger.journal[-1].kind is Kind.REPAYMENT
    audit(ledger.state, 2, 4)


def test_a_loan_between_banks_moves_reserves_and_creates_none() -> None:
    ledger = lending_ledger((4, 0, 9), (6, 0, 0), debt("p", A, B, 10))
    start = dict(ledger.state.balances)
    assert ledger.pay_on_credit(5, "p", A, (Loan(C, 6),)).accepted
    assert ledger.reserves() == (0, 10, 3)
    assert lent_only(ledger, start) == {
        Account("bank:2", "interbank_lending", "bank:0"): 6,
        Account("bank:0", "interbank_borrowing", "bank:2"): -6,
    }
    audit(ledger.state, 3, 13)
    assert ledger.debts(A) == (Loan(C, 6),)
    assert ledger.debts(C) == ()


def test_the_payee_can_lend_the_payer_the_money() -> None:
    ledger = lending_ledger((0, 5), (5, 0), debt("p", A, B, 5))
    assert ledger.pay_on_credit(1, "p", A, (Loan(B, 5),)).accepted
    assert (ledger.reserves(), ledger.debts(A)) == ((0, 5), (Loan(B, 5),))
    audit(ledger.state, 2, 5)


@pytest.mark.parametrize(
    ("payment", "issuer", "loans", "reason"),
    [
        ("p", A, (Loan(None, 7),), Reason.OVER_LIMIT),
        ("p", A, (Loan(None, 4), Loan(C, 3)), Reason.OVER_LIMIT),
        ("p", A, (Loan(None, 5),), Reason.UNFUNDED),  # one short of the payment
        ("p", A, (Loan(C, 3), Loan(D := 3, 3)), Reason.UNFUNDED),  # D has only 2
        ("p", B, (Loan(None, 6),), Reason.UNAUTHORIZED),
        ("x", A, (Loan(None, 6),), Reason.UNKNOWN),
        ("done", A, (Loan(None, 1),), Reason.WRONG_STATUS),
        ("p", A, (), Reason.EMPTY),
        ("p", A, (Loan(None, 3), Loan(None, 3)), Reason.DUPLICATE),
        ("p", A, (Loan(A, 6),), Reason.INVALID),
        ("p", A, (Loan(4, 6),), Reason.INVALID),
        ("p", A, (Loan(-1, 6),), Reason.INVALID),
        ("p", A, (Loan(None, 7), Loan(C, -1)), Reason.INVALID),
        ("p", A, (Loan(None, 6), Loan(C, 0)), Reason.INVALID),
        ("p", A, (Loan(None, 6.0),), Reason.INVALID),  # type: ignore[arg-type]
    ],
)
def test_bad_loans_are_refused_and_change_nothing(
    payment: str, issuer: int, loans: tuple[Loan, ...], reason: Reason
) -> None:
    owed = (debt("done", A, B, 1), debt("p", A, B, 10))
    ledger = lending_ledger((5, 0, 9, 2), (6, 6, 0, 0), *owed)
    assert ledger.commit(0, propose(ledger, "done")).accepted
    before = fingerprint(ledger.journal)
    assert ledger.pay_on_credit(1, payment, issuer, loans).reason is reason
    assert fingerprint(ledger.journal) == before
    assert ledger.pay_on_credit(1, "p", A, (Loan(None, 6),)).accepted  # just right


def test_earlier_debts_count_towards_the_limit() -> None:
    ledger = lending_ledger((0, 0, 9), (10, 0, 0), debt("p", A, B, 6), debt("q", A, B, 5))
    assert ledger.pay_on_credit(1, "p", A, (Loan(C, 6),)).accepted
    assert ledger.pay_on_credit(1, "q", A, (Loan(None, 5),)).reason is Reason.OVER_LIMIT


def test_nobody_borrows_unless_allowed_or_after_the_close() -> None:
    ledger = ledger_with((0, 0), [debt("p", A, B, 1)])
    assert ledger.pay_on_credit(1, "p", A, (Loan(None, 1),)).reason is Reason.OVER_LIMIT
    ledger = lending_ledger((0, 3), (9, 0), debt("p", A, B, 1), debt("q", A, B, 1))
    assert ledger.pay_on_credit(1, "p", A, (Loan(None, 1),)).accepted
    ledger.close()
    assert ledger.pay_on_credit(CUTOFF, "q", A, (Loan(None, 1),)).reason is Reason.CLOSED
    assert ledger.repay(CUTOFF, A, Loan(None, 1)).reason is Reason.CLOSED
    assert ledger.debts(A) == (Loan(None, 1),)  # still owed after the close
    audit(ledger.state, 2, 3)


@pytest.mark.parametrize(
    ("borrower", "loan", "reason"),
    [
        (A, Loan(None, 5), Reason.INVALID),  # more than it owes
        (A, Loan(B, 1), Reason.INVALID),  # owes B nothing
        (B, Loan(None, 1), Reason.INVALID),
        (A, Loan(None, 0), Reason.INVALID),
        (A, Loan(None, -1), Reason.INVALID),
        (7, Loan(None, 1), Reason.INVALID),
        (A, Loan(None, 4), Reason.UNFUNDED),
    ],
)
def test_bad_repayments_are_refused(borrower: int, loan: Loan, reason: Reason) -> None:
    ledger = lending_ledger((0, 2), (4, 0), debt("p", A, B, 4))
    assert ledger.pay_on_credit(1, "p", A, (Loan(None, 4),)).accepted
    before = ledger.version
    assert ledger.repay(2, borrower, loan).reason is reason
    assert ledger.version == before


@pytest.mark.parametrize("limits", [(1,), (1, -1), (1, 1, 1)])
def test_limits_must_match_the_banks(limits: tuple[int, ...]) -> None:
    with pytest.raises(ValueError, match="limit"):
        Ledger(opening(1, 1), "test", CUTOFF, limits)


def test_the_audit_catches_a_loan_booked_on_one_side() -> None:
    ledger = lending_ledger((0, 0), (4, 0), debt("p", A, B, 4))
    assert ledger.pay_on_credit(1, "p", A, (Loan(None, 4),)).accepted
    balances = ledger.state.balances
    balances[Account("bank:0", "central_bank_borrowing", "central_bank")] += 1
    balances[Account("bank:0", "equity")] -= 1
    with pytest.raises(AuditError, match=r"borrowing|loans_to_banks"):
        audit(ledger.state, 2, 0)
    balances[Account("bank:0", "central_bank_borrowing", "central_bank")] -= 1
    balances[Account("bank:0", "equity")] += 1
    with pytest.raises(AuditError, match="reserves total 4, expected 5"):
        audit(ledger.state, 2, 1)


# When banks borrow and repay


def day(
    reserves: tuple[int, ...],
    owed: list[Obligation],
    limits: tuple[int, ...] | None,
    *,
    last_loan: int = CUTOFF,
    times: tuple[int, ...] = (0, 100, 200, 1000),
    policy: Policy | None = None,
    banks: bool = False,
) -> DayRun:
    credit = Credit(limits, last_loan, banks) if limits else None
    return run_day(opening(*reserves), owed, times, CUTOFF, policy or GreedyPolicy(), credit=credit)


def kinds(run: DayRun) -> list[tuple[int, str]]:
    return [(r.time, r.kind) for r in run.ledger.journal if r.kind in ("loan", "repayment")]


def test_a_day_worked_by_hand() -> None:
    """A is 6 short at 0 and borrows it. At 100 it receives 5, repays 5. At 200 it repays the 1."""
    owed = [debt("p", A, B, 10), debt("q", B, A, 5, at=50), debt("r", B, A, 3, at=150)]
    run = day((4, 0), owed, (6, 0))
    assert kinds(run) == [(0, "loan"), (100, "repayment"), (200, "repayment")]
    assert run.ledger.reserves() == (2, 2)
    assert borrowing(run.ledger.journal, CUTOFF) == Borrowing(
        loans=1, lent=6, peak=6, in_use=6 * 100 + 1 * 100, unpaid=0, unpaid_banks=0, exposure=6
    )
    assert measure(run.ledger.journal, (4, 0), CUTOFF).delay == pytest.approx(
        (5 * 50 + 3 * 50) / (10 * 1000 + 5 * 950 + 3 * 850)
    )


def test_the_limit_binds_exactly() -> None:
    assert len(kinds(day((4, 0), [debt("p", A, B, 10)], (6, 0)))) == 1
    assert kinds(day((4, 0), [debt("p", A, B, 10)], (5, 0))) == []


def test_smaller_payments_borrow_first_and_ties_go_by_name() -> None:
    owed = [debt("a", A, B, 7), debt("b", A, C, 4), debt("c", A, C, 4)]
    run = day((0, 0, 0), owed, (8, 0, 0))
    settled = [r.transitions[0][0] for r in run.ledger.journal if r.kind is Kind.SETTLEMENT]
    assert settled == ["b", "c"]


def test_the_policy_decides_again_with_the_money_that_arrives() -> None:
    owed = [debt("p", A, B, 5), debt("q", B, C, 5)]
    run = day((0, 0, 0), owed, (5, 0, 0), times=(0, 1000))
    assert [d.time for d in run.decisions] == [0, 0, 1000]
    assert run.ledger.reserves() == (0, 0, 5)


class Idle:
    policy_id = "idle"

    def propose(self, snapshot: Snapshot) -> Proposal:
        return Proposal(snapshot.version, self.policy_id, (), Mode.ORDERED)


def test_a_bank_does_not_borrow_with_money_a_smaller_payment_will_use() -> None:
    """A holds 5. The 5 needs no loan, so the 6 must borrow all of itself, not 1."""
    owed = [debt("p", A, B, 5), debt("q", A, B, 6)]
    run = day((5, 0), owed, (5, 0), policy=Idle(), times=(0,))
    assert kinds(run) == []
    run = day((5, 0), owed, (6, 0), policy=Idle(), times=(0,))
    assert borrowing(run.ledger.journal, CUTOFF).lent == 6


def test_money_the_queue_needs_is_not_repaid_until_the_last_hour() -> None:
    """At 100 A receives 4 but still has 9 to pay, more than it can borrow for."""
    owed = [debt("p", A, B, 4), debt("big", A, B, 9, at=10), debt("in", B, A, 4, at=50)]
    early = day((0, 0), owed, (4, 0), last_loan=CUTOFF)
    assert kinds(early) == [(0, "loan"), (1000, "repayment")]
    late = day((0, 0), owed, (4, 0), last_loan=100)
    assert kinds(late) == [(0, "loan"), (100, "repayment")]


def test_no_loan_is_made_from_the_last_hour_on() -> None:
    owed = [debt("p", A, B, 4, at=100)]
    assert kinds(day((0, 0), owed, (4, 0), last_loan=101)) == [(100, "loan")]
    assert kinds(day((0, 0), owed, (4, 0), last_loan=100)) == []


def test_unpaid_loans_are_counted_and_stay_on_the_books() -> None:
    run = day((0, 0, 0), [debt("p", A, B, 4), debt("q", C, B, 2)], (4, 0, 2))
    found = borrowing(run.ledger.journal, CUTOFF)
    assert (found.unpaid, found.unpaid_banks, found.in_use) == (6, 2, 6 * CUTOFF)
    assert (found.peak, found.exposure, found.loans) == (6, 4, 2)


def test_banks_with_the_most_idle_money_lend_first() -> None:
    assert lenders(0, 5, (0, 4, 9, 9), (0, 0, 6, 0)) == (Loan(3, 5),)
    assert lenders(0, 12, (0, 4, 9, 9), (0, 0, 6, 0)) == (Loan(3, 9), Loan(1, 3))
    assert lenders(0, 16, (0, 4, 9, 9), (0, 0, 6, 0)) == (Loan(3, 9), Loan(1, 4), Loan(2, 3))
    assert lenders(0, 17, (0, 4, 9, 9), (0, 0, 6, 0)) == ()
    assert lenders(3, 5, (0, 4, 9, 9), (0, 0, 6, 0)) == (Loan(1, 4), Loan(2, 1))
    assert lenders(0, 1, (0, 4, 4), (0, 0, 0)) == (Loan(1, 1),)


def test_banks_lend_only_what_their_own_queue_does_not_need() -> None:
    owed = [debt("p", A, B, 4), debt("q", C, B, 9)]
    assert kinds(day((0, 0, 7), owed, (4, 0, 0), banks=True, times=(0,))) == []
    run = day((0, 0, 7), owed[:1], (4, 0, 0), banks=True, times=(0,))
    assert run.ledger.debts(A) == (Loan(C, 4),)


# Random days against a separate, simpler program


def reference(
    reserves: list[int],
    owed: list[Obligation],
    times: tuple[int, ...],
    limits: list[int],
    last_loan: int,
    banks: bool,
) -> tuple[dict[str, int], list[int], dict[tuple[int, int], int], int]:
    """Plain balances, no ledger. Uses the same policy, then its own borrowing."""  # fmt: skip
    policy, n = runner.POLICIES[RULE][0](), len(reserves)
    held = list(reserves)
    debts: defaultdict[tuple[int, int], int] = defaultdict(int)
    paid: dict[str, int] = {}
    used, before = 0, 0

    def settle(t: int) -> None:
        q = [
            o
            for o in sorted(owed, key=lambda o: (o.release_at, o.payment_id))
            if o.release_at <= t and o.payment_id not in paid
        ]
        shown = tuple(
            Queued(o.payment_id, o.sender, o.receiver, o.amount, o.release_at, o.due_at) for o in q
        )
        for pid in policy.propose(Snapshot(0, t, tuple(held), shown)).payment_ids:
            pay(next(o for o in q if o.payment_id == pid), t)

    def pay(o: Obligation, t: int) -> None:
        held[o.sender] -= o.amount
        held[o.receiver] += o.amount
        paid[o.payment_id] = t

    for t in times:
        used += sum(debts.values()) * (t - before)
        before = t
        settle(t)
        q = [o for o in owed if o.release_at <= t and o.payment_id not in paid]
        need = [sum(o.amount for o in q if o.sender == b) for b in range(n)]
        for b in range(n):
            free = held[b] - (0 if t >= last_loan else need[b])
            for lender in range(-1, n):
                x = max(0, min(free, debts[b, lender]))
                debts[b, lender] -= x
                held[b] -= x
                free -= x
                if lender >= 0:
                    held[lender] += x
        if t >= last_loan:
            continue
        moved, promised = False, [0] * n
        for o in sorted(q, key=lambda o: (o.amount, o.payment_id)):
            b = o.sender
            gap = o.amount + promised[b] - held[b]
            if gap <= 0:
                promised[b] += o.amount
                continue
            if sum(v for (x, _), v in debts.items() if x == b) + gap > limits[b]:
                continue
            if banks:
                spare = {x: held[x] - need[x] for x in range(n) if x != b and held[x] > need[x]}
                if sum(spare.values()) < gap:
                    continue
                while gap:
                    x = max(spare, key=lambda x: (spare[x], -x))
                    y = min(gap, spare.pop(x))
                    debts[b, x] += y
                    held[x] -= y
                    held[b] += y
                    gap -= y
            else:
                debts[b, -1] += gap
                held[b] += gap
            pay(o, t)
            need[b] -= o.amount
            moved = True
        if moved:
            settle(t)
    used += sum(debts.values()) * (CUTOFF - before)
    return paid, held, {k: v for k, v in debts.items() if v}, used


def random_day(rng: random.Random) -> tuple[tuple[int, ...], list[Obligation]]:
    n = rng.randint(2, 5)
    held = tuple(rng.randint(0, 12) for _ in range(n))
    owed = []
    for k in range(rng.randint(1, 25)):
        a, b = rng.sample(range(n), 2)
        owed.append(debt(f"p{k:02d}", a, b, rng.randint(1, 15), at=rng.randint(0, 900)))
    return held, owed


@pytest.mark.parametrize("banks", [False, True])
def test_random_days_match_a_separate_program_and_keep_every_rule(banks: bool) -> None:
    rng, times, lent, unpaid = random.Random(11), tuple(range(0, 1001, 100)), 0, 0
    for _ in range(400):
        held, owed = random_day(rng)
        limits = [rng.randint(0, 15) for _ in held]
        last = rng.choice([0, 500, 800, 1000])
        run = day(held, owed, tuple(limits), last_loan=last, banks=banks, times=times,
                  policy=runner.POLICIES[RULE][0]())  # fmt: skip
        paid, left, debts, used = reference(list(held), owed, times, limits, last, banks)
        journal = run.ledger.journal
        settled = {
            p: r.time for r in journal if r.kind is Kind.SETTLEMENT for p, _ in r.transitions
        }
        assert settled == paid
        assert run.ledger.reserves() == tuple(left)
        mine = {(b, -1 if x.lender is None else x.lender): x.amount
                for b in range(len(held)) for x in run.ledger.debts(b)}  # fmt: skip
        assert mine == debts
        found = borrowing(journal, CUTOFF)
        assert (found.in_use, found.unpaid) == (used, sum(debts.values()))
        lent, unpaid = lent + found.loans, unpaid + (found.unpaid > 0)

        # Every balance and debt can be rebuilt from the journal, and no limit was ever broken.
        assert rebuild(loads(dumps(journal))).balances == run.ledger.state.balances
        state = rebuild(())
        for record in journal:
            state.apply(record)
            audit(state, len(held), sum(held))
            for b, most in enumerate(limits):
                accounts = [a for a in state.balances if a.entity == f"bank:{b}"]
                owes = -sum(state.balances[a] for a in accounts if a.name.endswith("_borrowing"))
                assert 0 <= owes <= most
            if banks:
                assert not any(a.name == "loans_to_banks" for a in state.balances)
    assert lent > 300
    assert unpaid > 50


def test_credit_that_is_off_or_useless_changes_nothing() -> None:
    rng = random.Random(5)
    for _ in range(50):
        held, owed = random_day(rng)
        without = day(held, owed, None, policy=runner.POLICIES[RULE][0]())
        useless = day(held, owed, (0,) * len(held), policy=runner.POLICIES[RULE][0]())
        assert fingerprint(without.ledger.journal) == fingerprint(useless.ledger.journal)


def test_journals_from_before_credit_are_unchanged() -> None:
    saved = runner.read_rows(runner.ROOT / "results" / "limits" / "days.csv")
    row = next(r for r in saved if r["kind"] == "chaps" and r["arm"] == RULE
               and r["split"] == "0" and r["extra"] == "1.0")  # fmt: skip
    seed = chaps_study.test_seed()
    mine = run_cell(Cell("chaps", seed, int(row["day"]), RULE))
    assert (mine["journal"], mine["inputs"]) == (row["journal"], row["inputs"])
    assert str(mine["waited"]) == row["waited"]


# The least credit


def small_day(rng: random.Random) -> tuple[Flows, Day]:
    held, owed = random_day(rng)
    held = tuple(MILLION * h for h in held)
    owed = [Obligation(o.payment_id, o.sender, o.receiver, MILLION * o.amount, o.release_at,
                       o.release_at, CUTOFF) for o in owed]  # fmt: skip
    rich = (10**12,) * len(held)
    made = Day(0, Opening(held, rich, rich), tuple(owed))
    return flows(made, tuple(range(0, 1001, 100)), CUTOFF), made


def test_least_credit_by_hand() -> None:
    """A holds 4 and owes B 10 at once. B pays A 8 from the second decision on, 100 seconds later.

    To save all 10 x 200 + 8 x 100 of the waiting, A must owe 6 for 100 seconds. To save 8 x 100
    and 9 x 200 of it, 5 will do. Saving no more than 4 x 200 needs nothing.
    """
    f = Flows(((0, 1), (1, 0)), np.array([[10.0, 0.0], [10.0, 8.0]]), np.array([4.0, 0.0]),
              np.array([100.0, 100.0]), 2800.0)  # fmt: skip
    most = np.array([10.0, 0.0])
    for saved, want in ((2800.0, 600.0), (2700.0, 500.0), (800.0, 0.0)):
        limit, reached = least_credit(f, most, saved)
        assert limit == pytest.approx(want, abs=1e-6)
        assert reached == pytest.approx(want, abs=1e-6)


def test_a_limit_that_is_too_low_cannot_save_everything() -> None:
    f = Flows(((0, 1),), np.array([[10.0]]), np.array([4.0, 0.0]), np.array([100.0]), 1000.0)
    assert least_credit(f, np.array([3.0, 0.0]), 700.0)[0] == pytest.approx(300.0)
    with pytest.raises(RuntimeError, match="linear program"):
        least_credit(f, np.array([3.0, 0.0]), 701.0)


def test_the_least_credit_matches_a_second_solver_and_never_exceeds_what_a_day_used() -> None:
    from ortools.linear_solver import pywraplp  # type: ignore[import-untyped]

    rng, compared = random.Random(3), 0
    times = tuple(range(0, 1001, 100))
    while compared < 60:
        f, made = small_day(rng)
        limits = tuple(rng.randint(0, 15) * MILLION for _ in f.reserves)
        run = run_day(made.opening, made.obligations, times, CUTOFF, runner.POLICIES[RULE][0](),
                      credit=Credit(limits, CUTOFF))  # fmt: skip
        used = borrowing(run.ledger.journal, CUTOFF).in_use / MILLION
        if not used:
            continue
        compared += 1
        delay = measure(run.ledger.journal, made.opening.reserves, CUTOFF).delay
        assert delay is not None
        saved = (1 - delay) * f.possible * (1 - 1e-9)
        most = np.array(limits) / MILLION
        limit, reached = least_credit(f, most, saved)
        assert limit <= used + 1e-5
        assert limit == pytest.approx(reached, abs=1e-5)

        s = pywraplp.Solver.CreateSolver("GLOP")
        x = {(k, p): s.NumVar(0, f.due[k, p], "") for k in range(len(times))
             for p in range(len(f.pairs))}  # fmt: skip
        c = {(k, b): s.NumVar(0, most[b], "") for k in range(len(times)) for b in range(len(most))}
        for k in range(len(times)):
            for b in range(len(most)):
                out = sum(x[k, p] for p, (a, _) in enumerate(f.pairs) if a == b)
                back = sum(x[k, p] for p, (_, a) in enumerate(f.pairs) if a == b)
                s.Add(f.reserves[b] + back + c[k, b] - out >= 0)
            for p in range(len(f.pairs)):
                if k:
                    s.Add(x[k, p] >= x[k - 1, p])
        s.Add(sum(f.seconds[k] * v for (k, _), v in x.items()) >= saved)
        s.Minimize(sum(f.seconds[k] * v for (k, _), v in c.items()))
        assert s.Solve() == pywraplp.Solver.OPTIMAL
        assert limit == pytest.approx(s.Objective().Value(), abs=1e-4)


@given(seed=st.integers(0, 10**6), size=st.floats(0, 3))
@settings(max_examples=60, deadline=None)
def test_any_prices_give_a_true_limit(seed: int, size: float) -> None:
    rng = random.Random(seed)
    f, _ = small_day(rng)
    most = np.full(len(f.reserves), 20.0)
    saved = 0.5 * float((f.seconds[:, None] * f.due).sum())
    try:
        _, reached = least_credit(f, most, saved)
    except RuntimeError:
        return  # no schedule can save so much
    draw = np.random.default_rng(seed)
    short = draw.normal(0, size * 100, (len(f.seconds), len(f.reserves)))
    back = draw.normal(0, size * 100, (len(f.seconds) - 1, len(f.pairs)))
    assert certified_credit(f, most, saved, short, back, float(draw.normal(0, size))) <= (
        reached + 1e-6 * max(1.0, saved)
    )


# What the study runs


def test_a_cell_checks_what_it_is_given() -> None:
    for wrong in (Cell("chaps", 1, 13000, RULE, 0.25), Cell("chaps", 1, 13000, RULE, 0.0, "banks"),
                  Cell("chaps", 1, 13000, RULE, 0.25, "friends")):  # fmt: skip
        with pytest.raises(ValueError, match="limit"):
            run_cell(wrong)
    with pytest.raises(ValueError, match="compare"):
        run_cell(Cell("chaps", 1, 13000, RULE, least=True))


def test_a_real_day_on_credit() -> None:
    none = run_cell(Cell("chaps", 1, 13000, RULE))
    some = run_cell(Cell("chaps", 1, 13000, RULE, 1.0, "central bank", least=True))
    late = run_cell(Cell("chaps", 1, 13000, RULE, 1.0, "central bank", hours=3))
    banks = run_cell(Cell("chaps", 1, 13000, RULE, 1.0, "banks"))
    assert some["delay"] < none["delay"]
    assert none["inputs"] == some["inputs"] == banks["inputs"]
    assert (none["in_use"], none["loans"], none["least"]) == (0, 0, None)
    assert 0 < some["least"] <= some["in_use"]
    assert late["lent"] < some["lent"]
    assert banks["delay"] == pytest.approx(some["delay"], abs=0.002)
    assert set(none) == set(some)


def test_keys_tell_every_cell_apart() -> None:
    base = Cell("chaps", 1, 2, RULE)
    others = [Cell("simple", 1, 2, RULE), Cell("chaps", 2, 2, RULE), Cell("chaps", 1, 3, RULE),
              Cell("chaps", 1, 2, "NEXUS"), Cell("chaps", 1, 2, RULE, 1.0),
              Cell("chaps", 1, 2, RULE, 0.0, "banks"), Cell("chaps", 1, 2, RULE, split=100),
              Cell("chaps", 1, 2, RULE, hours=2),
              Cell("chaps", 1, 2, RULE, least=True)]  # fmt: skip
    assert len({c.key for c in [base, *others]}) == 10


def test_the_arms_are_those_in_the_plan() -> None:
    chaps, simple = credit_study.arms("chaps"), credit_study.arms("simple")
    assert len(chaps) == len(set(chaps)) == 20
    assert len(simple) == 6
    central = [(limit, who) for policy, limit, who, split, hours in chaps
               if (policy, split, hours) == (RULE, 0, 1)]  # fmt: skip
    assert sorted(central) == [(0.0, ""), (0.1, "central bank"), (0.25, "banks"),
                               (0.25, "central bank"), (0.5, "central bank"), (1.0, "banks"),
                               (1.0, "central bank"), (2.0, "central bank")]  # fmt: skip
    late = sorted((limit, hours) for _, limit, _, _, hours in chaps if hours != 1)
    assert late == list(itertools.product((0.25, 1.0), (0, 2, 3)))
    assert [w for w in chaps if credit_study.compared(w)] == [
        (RULE, 1.0, "central bank", 0, 1),
        (RULE, 1.0, "central bank", 100, 1),
    ]


def rows_of(**columns: list[float]) -> dict[int, dict[str, str]]:
    count = len(next(iter(columns.values())))
    return {d: {k: str(v[d]) for k, v in columns.items()} for d in range(count)}


def test_what_credit_bought() -> None:
    none, some = rows_of(waited=[100, 200]), rows_of(waited=[60, 90], in_use=[50, 50])
    assert credit_study.bought(none, some).estimate == pytest.approx(150 / 100)
    used = rows_of(in_use=[100, 300], least=[50, 250])
    assert credit_study.avoidable(used).estimate == pytest.approx(0.25)


def test_verdicts() -> None:
    def i(low: float, high: float) -> Interval:
        return Interval((low + high) / 2, low, high)

    fine, bad = i(-0.02, 0.01), i(0.01, 0.03)
    assert "helps materially" in credit_study.helps(i(0.06, 0.2), fine)
    assert "guardrail failed" in credit_study.helps(i(0.06, 0.2), bad)
    assert "no material" in credit_study.helps(i(-0.04, 0.04), fine)
    assert credit_study.helps(i(0.04, 0.06), fine) == "Inconclusive"
    assert "not worth" in credit_study.worth_building(i(0.1, 0.24))
    assert "deserves" in credit_study.worth_building(i(0.26, 0.3))
    assert credit_study.worth_building(i(0.2, 0.3)) == "Inconclusive"
    assert credit_study.method_beats_money(i(0.3, 0.4), i(0.1, 0.2)) == "contradicted"
    assert credit_study.method_beats_money(i(0.0, 0.1), i(0.2, 0.3)) == "not contradicted"
    assert credit_study.method_beats_money(i(0.0, 0.25), i(0.2, 0.3)) == "left open"


def test_the_whole_study_on_one_day_of_each_kind(tmp_path: Path) -> None:
    with credit_lab(tmp_path / "lab", 4) as lab:
        tables = credit_study.run(
            lab, 1, {"chaps": range(13000, 13001), "simple": range(13000, 13001)}
        )
    days, features = tables
    assert len(days) == 20 + 6
    assert len(features) == 2
    reaction_retest.save_tables(tmp_path / "out", tables, "x", {"plan": plan()})
    text = credit_study.write(tmp_path / "out").read_text()
    assert "## The three tests" in text
    assert "last loan 3 hours before close" in text
    assert "nan" not in text
    rows = runner.read_rows(tmp_path / "out" / "days.csv")
    found = credit_study.by_arm(rows)["chaps"]
    whole = found[RULE, 1.0, "central bank", 0, 1]
    used = sum(int(r["in_use"]) for r in whole.values()) / sum(
        int(r["due_value"]) for r in whole.values()
    )
    assert credit_study.average_loan(whole, 37_200) == f"{100 * used / 37_200:.2f}%"
    assert run_cell(Cell("chaps", 1, 13000, DESCRIBE))["simulated"] > 1000

    # The three tests and the cost, worked out again from the saved rows.
    def total(what: credit_study.What, name: str) -> float:
        return sum(float(r[name]) for r in found[what].values())

    none, modest = (RULE, 0.0, "", 0, 1), (RULE, 0.25, "central bank", 0, 1)
    solver, large = ("NEXUS", 0.25, "central bank", 0, 1), (RULE, 1.0, "central bank", 0, 1)
    lines = text.splitlines()
    tests = [x.split(" | ")[1] for x in lines if x.startswith(("| 1. ", "| 2. ", "| 3. "))]
    wanted = [1 - total(modest, "delay") / total(none, "delay"),
              1 - total(solver, "delay") / total(modest, "delay"),
              1 - total(large, "least") / total(large, "in_use")]  # fmt: skip
    assert [t.split("%")[0] for t in tests] == [f"{100 * w:+.1f}" for w in wanted]
    cost = total(large, "in_use") / 3600 * 1.56 / 10_000 / 1e6
    assert f"£{cost:.2f}m |" in next(x for x in text.splitlines() if x.startswith("| 100% | "))
    with pytest.raises(ValueError, match="twice"):
        credit_study.by_arm([*rows, rows[0]])


def test_a_bank_can_lend_what_arrives_after_it_has_borrowed() -> None:
    """E lends A 1 and C 2, and has nothing left. D's 3 then comes from A, which has just been paid
    2, and B, which has just been paid 1.
    """
    owed = [debt("p", 0, 1, 1), debt("q", 2, 0, 2), debt("r", 3, 1, 3)]
    run = day((0, 0, 0, 0, 3), owed, (1, 0, 2, 3, 0), banks=True, policy=Idle(), times=(0,))
    assert run.ledger.debts(0) == (Loan(4, 1),)
    assert run.ledger.debts(2) == (Loan(4, 2),)
    assert run.ledger.debts(3) == (Loan(0, 2), Loan(1, 1))


def test_a_cell_sets_each_banks_own_limit_and_the_right_lender() -> None:
    made = make("chaps", 1, 13000)
    held = made.day.opening.reserves
    assert len(set(held)) > 5
    for source, banks in (("central bank", False), ("banks", True)):
        credit = credit_for(
            Cell("chaps", 1, 13000, RULE, 0.25, source, hours=2), made.day, made.cutoff
        )
        assert credit == Credit(tuple(round(r / 4) for r in held), made.cutoff - 7200, banks)
    assert credit_for(Cell("chaps", 1, 13000, RULE), made.day, made.cutoff) is None
