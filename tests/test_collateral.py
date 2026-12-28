"""Bonds that back loans: the accounts, when banks pledge them, and what the study reads."""

import random
from pathlib import Path

import numpy as np
import pytest
from helpers import CUTOFF, A, B, GreedyPolicy, debt, opening, propose

from contract import Obligation, Policy, Reason, Snapshot
from contract import QueuedPayment as Queued
from gaia.audit import AuditError, audit
from gaia.collateral import Collateral
from gaia.credit import Credit
from gaia.engine import DayRun, run_day
from gaia.journal import CENTRAL_BANK, Account, Kind, dumps, fingerprint, loads, rebuild
from gaia.ledger import Bonds, Ledger, Loan
from study import collateral_study, credit, reaction_retest, runner
from study.collateral import (
    UPFRONT,
    Cell,
    Pledging,
    at_close,
    collateral_lab,
    credit_for,
    loss_name,
    plan,
    pledging,
    run_cell,
    worst_loss,
)
from study.collateral_study import NONE, Days, on_demand, saving, upfront
from study.credit import borrowing
from study.limits import make
from study.stats import Interval

RULE = "Swap, best-placed receiver"
TENTH = 1000  # a haircut of 10%


def bond_ledger(
    reserves: tuple[int, ...],
    limits: tuple[int, ...],
    collateral: Collateral,
    *owed: Obligation,
) -> Ledger:
    ledger = Ledger(opening(*reserves), "test", CUTOFF, limits, collateral)
    for d in owed:
        assert ledger.recognize(d).accepted
        assert ledger.release(d.release_at, d.payment_id, d.sender).accepted
    return ledger


# The accounts


def test_bonds_move_back_loans_and_come_home() -> None:
    c = Collateral((30, 0), (0, 0), TENTH, 60)
    ledger = bond_ledger((0, 0), (20, 0), c, debt("p", A, B, 9), debt("q", B, A, 9))
    pay = (Loan(None, 9),)
    assert ledger.bonds(A) == Bonds(30, 0, 0, 0)
    assert ledger.pay_on_credit(0, "p", A, pay).reason is Reason.UNBACKED
    assert ledger.pledge(0, A, 10).accepted
    assert ledger.bonds(A) == Bonds(20, 10, 0, 0)
    assert ledger.deliver(59).accepted
    assert ledger.pay_on_credit(59, "p", A, pay).reason is Reason.UNBACKED  # still on their way
    assert ledger.deliver(60).accepted
    assert ledger.bonds(A) == Bonds(20, 0, 10, 0)
    assert ledger.pay_on_credit(60, "p", A, pay).accepted
    audit(ledger.state, 2, 0, c)

    assert ledger.take_back(61, A, 1).reason is Reason.UNBACKED
    assert ledger.commit(61, propose(ledger, "q")).accepted
    assert ledger.repay(61, A, Loan(None, 8)).accepted
    assert ledger.take_back(62, A, 9).reason is Reason.UNBACKED  # 1 left would back nothing
    assert ledger.take_back(62, A, 8).accepted  # and 2 back the 1 still owed
    assert ledger.bonds(A) == Bonds(20, 0, 2, 8)
    assert ledger.pledge(62, A, 21).reason is Reason.UNFUNDED  # those returning cannot be used
    assert ledger.deliver(121).accepted and ledger.bonds(A).returning == 8
    assert ledger.deliver(122).accepted
    assert ledger.bonds(A) == Bonds(28, 0, 2, 0)
    audit(ledger.state, 2, 0, c)
    kinds = [r.kind for r in ledger.journal if r.kind in ("pledge", "take_back", "delivery")]
    assert kinds == [Kind.PLEDGE, Kind.DELIVERY, Kind.TAKE_BACK, Kind.DELIVERY]


def test_bonds_change_no_other_account() -> None:
    c = Collateral((30, 5), (4, 0), TENTH, 0)
    plain = Ledger(opening(3, 4), "test", CUTOFF)
    ledger = Ledger(opening(3, 4), "test", CUTOFF, (0, 0), c)
    assert ledger.pledge(1, B, 5).accepted and ledger.deliver(1).accepted
    mine = {k: v for k, v in ledger.state.balances.items() if not k.name.startswith("bond")}
    assert mine == plain.state.balances
    assert {k: v for k, v in ledger.state.balances.items() if k.name == "bond_funding"} == {
        Account("bank:0", "bond_funding"): -30,
        Account("bank:1", "bond_funding"): -5,
    }


def test_the_backing_is_exact() -> None:
    c = Collateral((1,), (0,), 350, 0)
    for loan in range(1, 3000):
        bonds = c.needed(loan)
        assert c.backs(bonds) >= loan > c.backs(bonds - 1)
    assert (c.needed(0), c.backs(0)) == (0, 0)


def test_loans_from_banks_need_no_bonds_and_do_not_use_up_backing() -> None:
    c = Collateral((10, 0, 0), (10, 0, 0), 0, 0)
    ledger = bond_ledger((0, 0, 9), (20, 0, 0), c, debt("p", A, B, 9), debt("q", A, B, 10))
    assert ledger.pay_on_credit(0, "p", A, (Loan(2, 9),)).accepted
    assert ledger.pay_on_credit(0, "q", A, (Loan(None, 10),)).accepted
    audit(ledger.state, 3, 9, c)


def test_backing_counts_all_that_is_owed_to_the_central_bank_and_nothing_else() -> None:
    c = Collateral((10, 0, 0), (10, 0, 0), 0, 0)
    owed = (debt("p", A, B, 6), debt("q", A, B, 9), debt("r", A, B, 5))
    ledger = bond_ledger((0, 0, 9), (50, 0, 0), c, *owed)
    assert ledger.pay_on_credit(0, "p", A, (Loan(None, 6),)).accepted
    assert ledger.pay_on_credit(0, "q", A, (Loan(None, 4), Loan(2, 5))).accepted
    assert ledger.pay_on_credit(0, "r", A, (Loan(None, 1), Loan(2, 4))).reason is Reason.UNBACKED


@pytest.mark.parametrize(
    ("owner", "amount", "reason"),
    [
        (A, 0, Reason.INVALID),
        (A, -1, Reason.INVALID),
        (A, 1.0, Reason.INVALID),
        (2, 1, Reason.INVALID),
        (-1, 1, Reason.INVALID),
        (A, 7, Reason.UNFUNDED),
        (B, 1, Reason.UNFUNDED),
    ],
)
def test_bad_moves_are_refused_and_change_nothing(owner: int, amount: int, reason: Reason) -> None:
    c = Collateral((12, 0), (6, 0), 0, 10)
    ledger = bond_ledger((0, 0), (9, 9), c)
    before = fingerprint(ledger.journal)
    assert ledger.pledge(1, owner, amount).reason is reason
    assert ledger.take_back(1, owner, amount).reason is reason
    assert fingerprint(ledger.journal) == before
    assert ledger.pledge(1, A, 6).accepted and ledger.take_back(1, A, 6).accepted
    ledger.close()
    assert ledger.pledge(CUTOFF, A, 1).reason is Reason.CLOSED
    assert ledger.take_back(CUTOFF, A, 1).reason is Reason.CLOSED
    assert ledger.deliver(CUTOFF).reason is Reason.CLOSED


def test_no_bonds_without_collateral() -> None:
    ledger = Ledger(opening(1, 1), "test", CUTOFF, (5, 5))
    assert ledger.pledge(0, A, 1).reason is Reason.INVALID
    assert ledger.take_back(0, A, 1).reason is Reason.INVALID
    assert ledger.bonds(A) == Bonds(0, 0, 0, 0)


def test_collateral_must_make_sense() -> None:
    for wrong in (((1, 1), (0,), 0, 0), ((1,), (2,), 0, 0), ((1,), (-1,), 0, 0),
                  ((1,), (0,), 10_000, 0), ((1,), (0,), -1, 0), ((1,), (0,), 0, -1)):  # fmt: skip
        with pytest.raises(ValueError, match=r"bonds|haircut"):
            Collateral(*wrong)
    with pytest.raises(ValueError, match="bonds"):
        Ledger(opening(1, 1), "test", CUTOFF, (1, 1), Collateral((1,), (0,), 0, 0))
    with pytest.raises(ValueError, match="central bank"):
        Credit((1, 1), 5, True, Collateral((1, 1), (0, 0), 0, 0))


def test_the_audit_catches_unbacked_loans_and_lost_bonds() -> None:
    c = Collateral((10, 0), (10, 0), TENTH, 0)
    ledger = bond_ledger((0, 0), (9, 0), c, debt("p", A, B, 9))
    assert ledger.pay_on_credit(0, "p", A, (Loan(None, 9),)).accepted
    audit(ledger.state, 2, 0, c)
    balances = ledger.state.balances
    pledged = Account("bank:0", "bonds_pledged", CENTRAL_BANK)
    balances[pledged] -= 1
    balances[Account("bank:0", "bonds")] += 1
    with pytest.raises(AuditError, match="backed by bonds worth only 9"):
        audit(ledger.state, 2, 0, c)
    balances[pledged] += 2
    balances[Account("bank:0", "bonds")] -= 1
    balances[Account("bank:0", "bond_funding")] -= 1
    with pytest.raises(AuditError, match="worth 11, expected 10"):
        audit(ledger.state, 2, 0, c)


# When banks pledge


def day(
    reserves: tuple[int, ...],
    owed: list[Obligation],
    limits: tuple[int, ...],
    collateral: Collateral | None,
    *,
    last_loan: int = CUTOFF,
    times: tuple[int, ...] = (0, 100, 200, 300, 1000),
    policy: Policy | None = None,
) -> DayRun:
    terms = Credit(limits, last_loan, collateral=collateral)
    return run_day(opening(*reserves), owed, times, CUTOFF, policy or GreedyPolicy(), credit=terms)


def moves(run: DayRun) -> list[tuple[int, str]]:
    wanted = ("pledge", "take_back", "delivery", "loan", "repayment")
    return [(r.time, str(r.kind)) for r in run.ledger.journal if r.kind in wanted]


def test_a_day_worked_by_hand() -> None:
    """A is 9 short at 0 and sends bonds worth 10, which take 150 seconds. They are there at 200,
    so it borrows then. It is paid 9 at 250, repays at 300, and leaves the bonds or takes them back.
    """
    owed = [debt("p", A, B, 9), debt("q", B, A, 9, at=250)]
    for keep in (True, False):
        c = Collateral((20, 0), (0, 0), TENTH, 150, keep)
        run = day((0, 0), owed, (18, 0), c)
        wanted = [(0, "pledge"), (200, "delivery"), (200, "loan"), (300, "repayment")]
        assert moves(run) == wanted + ([] if keep else [(300, "take_back"), (1000, "delivery")])
        found = pledging(run.ledger.journal, CUTOFF)
        assert found == Pledging(1, 10 * 1000, 10, 10, 10 if keep else 0)
        assert borrowing(run.ledger.journal, CUTOFF).in_use == 9 * 100


def test_peaks_are_each_banks_own() -> None:
    """A sets 6 aside from 0 to 100 and B 4 from 200 on, so the most at once is 6 and the sum 10."""
    owed = [debt("p", A, B, 6), debt("q", B, A, 6, at=50), debt("r", B, A, 4, at=150)]
    run = day((0, 0), owed, (6, 9), Collateral((6, 9), (0, 0), 0, 0, keep=False))
    assert pledging(run.ledger.journal, CUTOFF) == Pledging(2, 6 * 100 + 4 * 800, 10, 6, 4)


def test_smaller_payments_are_backed_first_and_nothing_is_sent_twice() -> None:
    """A wants 3, 4 and 5 and may owe 8. It sends for 7 at 0, and for no more at 100."""
    owed = [debt("a", A, B, 5), debt("b", A, B, 4), debt("c", A, B, 3)]
    run = day((0, 0), owed, (8, 0), Collateral((8, 0), (0, 0), 0, 200), times=(0, 100, 200))
    sent = [r.lines[1].amount for r in run.ledger.journal if r.kind is Kind.PLEDGE]
    assert sent == [3, 4]
    assert [m for m in moves(run) if m[1] == "loan"] == [(200, "loan")] * 2


def test_money_a_waiting_payment_will_use_is_not_counted_twice() -> None:
    """A holds 2. The 3 needs 1 more. The 4 must then be borrowed whole, so bonds for 5 are sent."""
    owed = [debt("p", A, B, 3), debt("q", A, B, 4)]
    run = day((2, 0), owed, (9, 0), Collateral((9, 0), (0, 0), 0, 100), times=(0,))
    assert run.ledger.bonds(A) == Bonds(4, 5, 0, 0)


def test_no_bonds_are_sent_that_would_arrive_too_late() -> None:
    owed = [debt("p", A, B, 5, at=100)]
    c = Collateral((5, 0), (0, 0), 0, 100)
    assert moves(day((0, 0), owed, (5, 0), c, last_loan=201))[0] == (100, "pledge")
    assert moves(day((0, 0), owed, (5, 0), c, last_loan=200)) == []


def test_bonds_waited_for_are_not_taken_back_and_the_opening_pledge_stays() -> None:
    """A starts with 2 pledged and sends 3 more. They stay while the loan waits, and go once it is
    repaid."""
    owed = [debt("p", A, B, 5), debt("q", B, A, 5, at=150)]
    c = Collateral((5, 0), (2, 0), 0, 100, keep=False)
    run = day((0, 0), owed, (5, 0), c, last_loan=900)
    assert moves(run) == [
        (0, "pledge"), (100, "delivery"), (100, "loan"), (200, "repayment"), (200, "take_back"),
        (300, "delivery"),
    ]  # fmt: skip
    assert run.ledger.bonds(A) == Bonds(3, 0, 2, 0)


def test_spare_bonds_go_back_in_the_last_hour_too() -> None:
    owed = [debt("p", A, B, 5), debt("q", B, A, 5, at=150)]
    run = day((0, 0), owed, (5, 0), Collateral((5, 0), (0, 0), 0, 0, keep=False), last_loan=200)
    assert (200, "take_back") in moves(run)
    assert run.ledger.bonds(A) == Bonds(5, 0, 0, 0)


# Random days against a separate, simpler program


def reference(
    reserves: list[int],
    owed: list[Obligation],
    times: tuple[int, ...],
    limits: list[int],
    last_loan: int,
    start: list[int],
    wait: int,
    keep: bool,
) -> tuple[dict[str, int], list[int], list[int], int, list[int]]:
    """Plain balances, no ledger and no haircut. Each bond is a separate item with its own state:
    0 at home, 1 on its way out until a time, 2 pledged, 3 on its way back until a time.
    """
    policy, n = runner.POLICIES[RULE][0](), len(reserves)
    held, debts = list(reserves), [0] * n
    bonds = [[[2, 0] if k < start[b] else [0, 0] for k in range(limits[b])] for b in range(n)]
    paid: dict[str, int] = {}
    aside, before, peaks = 0, 0, list(start)

    def count(b: int, *states: int) -> int:
        return sum(x[0] in states for x in bonds[b])

    def move(b: int, source: int, target: int, amount: int, t: int) -> None:
        for x in [x for x in bonds[b] if x[0] == source][:amount]:
            x[:] = [target, t + wait]
        arrive(t)

    def arrive(t: int) -> None:
        for x in (x for each in bonds for x in each):
            if x[0] in (1, 3) and x[1] <= t:
                x[0] = 2 if x[0] == 1 else 0

    def pay(o: Obligation, t: int) -> None:
        held[o.sender] -= o.amount
        held[o.receiver] += o.amount
        paid[o.payment_id] = t

    def settle(t: int) -> None:
        q = [o for o in sorted(owed, key=lambda o: (o.release_at, o.payment_id))
             if o.release_at <= t and o.payment_id not in paid]  # fmt: skip
        shown = tuple(
            Queued(o.payment_id, o.sender, o.receiver, o.amount, o.release_at, o.due_at) for o in q
        )
        for pid in policy.propose(Snapshot(0, t, tuple(held), shown)).payment_ids:
            pay(next(o for o in q if o.payment_id == pid), t)

    for t in times:
        aside += sum(count(b, 1, 2, 3) for b in range(n)) * (t - before)
        before = t
        settle(t)
        arrive(t)
        q = [o for o in owed if o.release_at <= t and o.payment_id not in paid]
        for b in range(n):
            need = 0 if t >= last_loan else sum(o.amount for o in q if o.sender == b)
            x = max(0, min(held[b] - need, debts[b]))
            debts[b] -= x
            held[b] -= x
        promised, asked, moved = [0] * n, [0] * n, False
        for o in sorted(q, key=lambda o: (o.amount, o.payment_id)) if t < last_loan else []:
            b = o.sender
            gap = o.amount + promised[b] - held[b]
            if gap <= 0:
                promised[b] += o.amount
                continue
            total = debts[b] + asked[b] + gap
            if total > limits[b]:
                continue
            if t + wait < last_loan:
                move(b, 0, 1, max(0, total - count(b, 1, 2)), t)
            peaks[b] = max(peaks[b], count(b, 1, 2, 3))
            if total > count(b, 2):
                asked[b] += gap
                promised[b] = held[b]
                continue
            debts[b] += gap
            held[b] += gap
            pay(o, t)
            moved = True
        if not keep:
            for b in range(n):
                spare = count(b, 1, 2) - max(start[b], debts[b] + asked[b])
                spare = min(spare, count(b, 2) - max(start[b], debts[b]))
                move(b, 2, 3, max(0, spare), t)
        if moved:
            settle(t)
    aside += sum(count(b, 1, 2, 3) for b in range(n)) * (CUTOFF - before)
    return paid, held, debts, aside, peaks


def random_day(rng: random.Random) -> tuple[tuple[int, ...], list[Obligation]]:
    n = rng.randint(2, 5)
    held = tuple(rng.randint(0, 12) for _ in range(n))
    owed = []
    for k in range(rng.randint(1, 25)):
        a, b = rng.sample(range(n), 2)
        owed.append(debt(f"p{k:02d}", a, b, rng.randint(1, 15), at=rng.randint(0, 900)))
    return held, owed


@pytest.mark.parametrize("keep", [True, False])
def test_random_days_match_a_separate_program_and_keep_every_rule(keep: bool) -> None:
    rng, times, lent, returned = random.Random(21), tuple(range(0, 1001, 100)), 0, 0
    for _ in range(400):
        held, owed = random_day(rng)
        limits = [rng.randint(0, 20) for _ in held]
        start = [rng.choice([0, 0, rng.randint(0, x)]) for x in limits]
        last, wait = rng.choice([500, 800, 1000]), rng.choice([0, 50, 100, 250, 400])
        c = Collateral(tuple(limits), tuple(start), 0, wait, keep)
        run = day(held, owed, tuple(limits), c, last_loan=last, times=times,
                  policy=runner.POLICIES[RULE][0]())  # fmt: skip
        paid, left, debts, aside, peaks = reference(
            list(held), owed, times, limits, last, start, wait, keep
        )
        journal = run.ledger.journal
        settled = {
            p: r.time for r in journal if r.kind is Kind.SETTLEMENT for p, _ in r.transitions
        }
        assert settled == paid
        assert run.ledger.reserves() == tuple(left)
        assert [sum(x.amount for x in run.ledger.debts(b)) for b in range(len(held))] == debts
        found = pledging(journal, CUTOFF)
        assert (found.aside, found.aside_peak) == (aside, sum(peaks))
        lent += borrowing(journal, CUTOFF).loans
        returned += sum(r.kind is Kind.TAKE_BACK for r in journal)
        assert rebuild(loads(dumps(journal))).balances == run.ledger.state.balances
        state = rebuild(())
        for record in journal:
            state.apply(record)
            audit(state, len(held), sum(held), c)
    assert lent > 300
    assert (returned > 100) != keep


def test_no_wait_and_pledging_everything_give_the_days_of_credit_alone() -> None:
    rng = random.Random(8)
    for _ in range(150):
        held, owed = random_day(rng)
        limits = tuple(rng.randint(0, 20) for _ in held)
        n, runs = len(held), []
        full = tuple(Collateral((0,), (0,), 350, 0).needed(x) for x in limits)
        for c in (None, Collateral(full, full, 350, 500), Collateral(full, (0,) * n, 350, 0),
                  Collateral(full, (0,) * n, 350, 0, keep=False)):  # fmt: skip
            run = day(held, owed, limits, c, last_loan=800, policy=runner.POLICIES[RULE][0]())
            names = (Kind.LOAN, Kind.REPAYMENT, Kind.SETTLEMENT)
            runs.append([(r.time, r.kind, r.lines) for r in run.ledger.journal if r.kind in names])
        assert runs[0] == runs[1] == runs[2] == runs[3]


# The lender's risk


def test_the_worst_loss_by_hand() -> None:
    """At the close A owes 90 with 100 pledged, and B owes 40 with 60 pledged, at a haircut of 10%.
    A fall of 20% leaves A 10 short and B covered. Bonds with a haircut of 20% would be 112.5.
    """
    c = Collateral((200, 60, 0), (100, 60, 0), TENTH, 500)
    owed = (debt("p", 0, 2, 90), debt("q", 1, 2, 40))
    ledger = bond_ledger((0, 0, 0), (180, 54, 0), c, *owed)
    assert ledger.pay_on_credit(0, "p", 0, (Loan(None, 90),)).accepted
    assert ledger.pay_on_credit(0, "q", 1, (Loan(None, 40),)).accepted
    assert ledger.pledge(900, 0, 100).accepted  # still on its way at the close
    ledger.close()
    close = at_close(ledger.journal)
    assert close == {"bank:0": (90, 100), "bank:1": (40, 60)}
    assert worst_loss(close, TENTH, 0.2, TENTH) == pytest.approx(10)
    assert worst_loss(close, TENTH, 0.4, TENTH) == pytest.approx(30)
    assert worst_loss(close, TENTH, 0.1, TENTH) == pytest.approx(0)
    assert worst_loss(close, TENTH, 0.4, 2000) == pytest.approx(90 - 112.5 * 0.6)
    assert worst_loss({}, TENTH, 1.0, TENTH) == 0
    assert worst_loss({"a": (5, 9), "b": (7, 8)}, 0, 0.5, 0) == pytest.approx(3)


def test_a_bank_that_has_repaid_is_not_a_borrower_at_the_close() -> None:
    owed = [debt("p", A, B, 9), debt("q", B, A, 9, at=50)]
    run = day((0, 0), owed, (9, 0), Collateral((10, 0), (10, 0), TENTH, 0))
    assert borrowing(run.ledger.journal, CUTOFF).loans == 1
    assert at_close(run.ledger.journal) == {}


# What the study runs


def test_a_cell_sets_up_each_way_of_pledging() -> None:
    made = make("chaps", 1, 14500)
    held, day_, cutoff = made.day.opening.reserves, made.day, made.cutoff
    assert credit_for(Cell("chaps", 1, 14500), day_, cutoff) is None
    for limit, start in ((1.0, 0.0), (0.25, 0.0), (1.0, 0.25)):
        got = credit_for(Cell("chaps", 1, 14500, limit, 10, start, False), day_, cutoff)
        assert got is not None and got.collateral is not None
        assert got.limits == tuple(round(limit * r) for r in held)
        assert got.last_loan == cutoff - 3600
        c = got.collateral
        assert (c.haircut, c.wait, c.keep) == (350, 600, False)
        assert c.bonds == tuple(-(-x * 10_000 // 9_650) for x in got.limits)
        assert c.pledged == tuple(-(-round(start * r) * 10_000 // 9_650) for r in held)
    got = credit_for(Cell("chaps", 1, 14500, 0.5), day_, cutoff)
    assert got is not None and got.collateral is not None
    assert got.collateral.pledged == got.collateral.bonds
    for wrong in (Cell("chaps", 1, 1, 0.0, 10), Cell("chaps", 1, 1, 1.0, -2),
                  Cell("chaps", 1, 1, 0.5, 10, 0.6), Cell("chaps", 1, 1, 1.0, UPFRONT, 0.5),
                  Cell("chaps", 1, 1, keep=False)):  # fmt: skip
        with pytest.raises(ValueError, match="pledg"):
            credit_for(wrong, day_, cutoff)


def test_a_real_day_matches_phase_11_and_slows_with_the_wait() -> None:
    old = credit.run_cell(credit.Cell("chaps", 1, 14500, RULE, 1.0, "central bank"))
    start = run_cell(Cell("chaps", 1, 14500, 1.0))
    none = run_cell(Cell("chaps", 1, 14500, 1.0, 0))
    hour = run_cell(Cell("chaps", 1, 14500, 1.0, 60))
    same = ("delay", "bank_tail", "waited", "in_use", "peak", "unpaid", "loans", "inputs")
    for name in same:
        assert old[name] == start[name] == none[name]
    assert hour["delay"] > none["delay"]
    assert 0 < hour["aside_peak"] < start["aside_peak"]
    assert start["aside"] == start["aside_peak"] * 37_200
    assert start["loss_20_850"] >= start["loss_10_850"] >= 0
    # Bonds that only just back each loan lose 1 - 0.8 / (1 - haircut) of it in a fall of 20%.
    bare = run_cell(Cell("simple", 1, 14500, 1.0, 0, keep=False))
    assert bare["loss_20_350"] > 0
    assert bare["loss_20_850"] / bare["loss_20_350"] == pytest.approx(
        (1 - 0.8 / 0.915) / (1 - 0.8 / 0.965), rel=1e-6
    )
    off = run_cell(Cell("chaps", 1, 14500))
    was = credit.run_cell(credit.Cell("chaps", 1, 14500, RULE))
    assert off["journal"] == was["journal"]
    assert (off["aside"], off["loss_20_350"]) == (0, 0)


def test_keys_tell_every_cell_apart() -> None:
    base = Cell("chaps", 1, 2, 1.0, 10)
    others = [Cell("simple", 1, 2, 1.0, 10), Cell("chaps", 2, 2, 1.0, 10),
              Cell("chaps", 1, 3, 1.0, 10), Cell("chaps", 1, 2, 0.5, 10),
              Cell("chaps", 1, 2, 1.0, 60), Cell("chaps", 1, 2, 1.0, 10, 0.25),
              Cell("chaps", 1, 2, 1.0, 10, keep=False), Cell("chaps", 1, 2, 1.0, 10, split=100),
              Cell("chaps", 1, 2, 1.0, 10, describe=True)]  # fmt: skip
    assert len({c.key for c in [base, *others]}) == 10


def test_the_arms_are_those_in_the_plan() -> None:
    chaps, simple = collateral_study.arms("chaps"), collateral_study.arms("simple")
    assert len(chaps) == len(set(chaps)) == 30
    assert simple == [NONE, upfront(1.0), *(on_demand(1.0, w) for w in (0, 10, 60))]
    assert [w[0] for w in chaps if w[1] == UPFRONT and not w[4]] == [
        0, 0.1, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0
    ]  # fmt: skip
    assert [w[1] for w in chaps if w[0] == 1.0 and w[1] >= 0 and w[2:] == (0.0, True, 0)] == [
        0, 2, 10, 30, 60, 120, 240
    ]  # fmt: skip
    assert sum(w[0] == 0.25 for w in chaps) == 4
    assert sum(w[2] == 0.25 for w in chaps) == sum(not w[3] for w in chaps) == 3
    assert [w[1] for w in chaps if w[4] == 100] == [UPFRONT, 0, 10, 60]


def rows_of(**columns: list[float]) -> Days:
    count = len(next(iter(columns.values())))
    return {d: {k: str(v[d]) for k, v in columns.items()} for d in range(count)}


def test_collateral_saved_for_the_same_delay() -> None:
    """Limits of 0, 50% and 100% give delays of 10, 6 and 4 with 0, 50 and 100 set aside. A delay
    of 5 needs 75, so 30 is 60% less. A delay of 3 is compared with 100."""
    curve = {
        1.0: rows_of(delay=[3, 5], aside_peak=[90, 110]),
        0.0: rows_of(delay=[9, 11], aside_peak=[0, 0]),
        0.5: rows_of(delay=[5, 7], aside_peak=[50, 50]),
    }
    assert saving(curve, rows_of(delay=[4, 6], aside_peak=[30, 30])).estimate == pytest.approx(0.6)
    assert saving(curve, rows_of(delay=[3, 3], aside_peak=[30, 30])).estimate == pytest.approx(0.7)
    assert saving(curve, rows_of(delay=[8, 8], aside_peak=[50, 50])).estimate == pytest.approx(-1)
    assert saving(curve, curve[0.5]).estimate == pytest.approx(0)
    rng = np.random.default_rng(1)
    many = {x: rows_of(delay=list(10 - 6 * x + rng.normal(0, 1, 60)),
                       aside_peak=[100 * x] * 60) for x in (0.0, 0.5, 1.0)}  # fmt: skip
    arm = rows_of(delay=list(rng.normal(7, 1, 60)), aside_peak=[30.0] * 60)
    wide, narrow = saving(many, arm, level=0.98), saving(many, arm, level=0.9)
    assert wide.low < narrow.low < narrow.estimate == wide.estimate < narrow.high < wide.high


def test_verdicts() -> None:
    def i(low: float, high: float) -> Interval:
        return Interval((low + high) / 2, low, high)

    fine, bad, m = i(-0.02, 0.01), i(0.01, 0.03), collateral_study
    assert "saves collateral" in m.saves(i(0.26, 0.4))
    assert "No material" in m.saves(i(0.1, 0.24))
    assert m.saves(i(0.2, 0.3)) == "Inconclusive"
    assert m.matters(i(0.06, 0.2), fine, "yes", "no") == "yes"
    assert "guardrail failed" in m.matters(i(0.06, 0.2), bad, "yes", "no")
    assert m.matters(i(-0.04, 0.04), fine, "yes", "no") == "no"
    assert m.matters(i(0.04, 0.06), fine, "yes", "no") == "Inconclusive"
    assert m.matters(i(-0.06, 0.01), fine, "yes", "no") == "Inconclusive"
    assert m.instant_matters(i(0.0, 0.04)) == "contradicted"
    assert m.instant_matters(i(0.06, 0.08)) == "not contradicted"
    assert m.instant_matters(i(0.04, 0.08)) == "left open"


def test_the_whole_study_on_two_days_of_each_kind(tmp_path: Path) -> None:
    chosen = range(14500, 14502)
    with collateral_lab(tmp_path / "lab", 4) as lab:
        tables = collateral_study.run(lab, 1, {"chaps": chosen, "simple": chosen})
    days, features = tables
    assert (len(days), len(features)) == (2 * (30 + 5), 4)
    reaction_retest.save_tables(tmp_path / "out", tables, "x", {"plan": plan()})
    text = collateral_study.write(tmp_path / "out").read_text()
    assert "nan" not in text
    rows = runner.read_rows(tmp_path / "out" / "days.csv")
    found = collateral_study.by_arm(rows)["chaps"]

    # The three tests, and one line of each table, worked out again from the saved rows.
    def total(what: collateral_study.What, name: str) -> float:
        return sum(float(r[name]) for r in found[what].values())

    instant, brief, hour = (on_demand(1.0, w) for w in (0, 10, 60))
    points = sorted((total(upfront(x), "delay"), total(upfront(x), "aside_peak"))
                    for x in (0.0, *plan()["upfront"]))  # fmt: skip
    d = total(hour, "delay")
    k = next(k for k in range(9) if points[k][0] <= d <= points[k + 1][0])
    (d0, a0), (d1, a1) = points[k], points[k + 1]
    same = a0 + (a1 - a0) * (d - d0) / (d1 - d0)
    wanted = [1 - total(hour, "aside_peak") / same, 1 - total(instant, "delay") / d,
              1 - total(instant, "delay") / total(brief, "delay")]  # fmt: skip
    lines = text.splitlines()
    tests = [x.split(" | ")[1] for x in lines if x.startswith(("| 1. ", "| 2. ", "| 3. "))]
    assert [t.split("%")[0] for t in tests] == [f"{100 * w:+.1f}" for w in wanted]
    speed = next(x for x in lines if x.startswith("| 60 minutes")).split(" | ")
    assert speed[1].split("%")[0] == f"{100 * wanted[0]:+.1f}"
    assert speed[3].split("%")[0] == f"{100 * wanted[1]:+.1f}"
    main = next(x for x in lines if x.startswith("| When needed, in 60 minutes, limit 100% |"))
    value = total(hour, "due_value")
    assert main.split(" | ")[5] == f"{100 * total(hour, 'aside') / value / 37_200:.2f}%"
    assert main.split(" | ")[6] == f"{100 * total(hour, 'aside_peak') / value:.2f}%"
    late = lines[lines.index("## What the lender could lose") :]
    bare = on_demand(1.0, 0, keep=False)
    loss = next(x for x in late if x.startswith(f"| {collateral_study.named(bare)} |"))
    losses = [total(bare, loss_name(fall, haircut)) / 2 / 1e6
              for haircut in (350, 850) for fall in (0.05, 0.1, 0.2)]  # fmt: skip
    assert max(losses) > 1
    assert loss.strip("| ").split(" | ")[1:] == [f"£{x:,.0f}m" for x in losses]
    for name in ("taken back when not needed", "25% at the start", "split at £100m"):
        assert name in text
    with pytest.raises(ValueError, match="twice"):
        collateral_study.by_arm([*rows, rows[0]])
