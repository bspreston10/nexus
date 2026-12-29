"""Bond trading when credit stops, haircuts rise or someone fails."""

import itertools
import random
from collections import Counter
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from test_securities import (
    CUTOFF,
    TENTH,
    A,
    B,
    C,
    Model,
    ask,
    balance,
    ledger_with,
    random_day,
    shot,
    trade,
)

from contract import Mode, Proposal, Reason
from contract.trades import Trade, TradePolicy, TradeSnapshot
from gaia.journal import CENTRAL_BANK, Account, Kind, Status, dumps, loads, rebuild
from gaia.securities import (
    Failure,
    Holdings,
    SecuritiesAuditError,
    SecuritiesLedger,
    Terms,
    TradeRun,
    audit,
    run_trades,
)
from nexus.trades import Backup, NexusTrades, OneByOne, Together, by_rule, payable
from study import reaction_retest, runner, securities, shocks_study
from study.reaction import Lab
from study.securities import ONE, SIMPLE, holdings, settled_at
from study.shocks import (
    BACKUP,
    Cell,
    damage,
    lender_losses,
    plan,
    run_cell,
    shocks,
    shocks_lab,
    strikes_at,
    usual,
    without,
)
from study.shocks_study import CALM, FAILURE, How, What
from study.stats import Interval

HALF = 5000  # a haircut of 50%
DAY = 18_000


def check(ledger: SecuritiesLedger) -> None:
    audit(ledger.state, ledger.opening, ledger.trades, ledger.first_haircut)


def owes(ledger: SecuritiesLedger, who: int) -> int:
    return -balance(ledger, who, "borrowing", CENTRAL_BANK)


# The ledger


def borrower() -> SecuritiesLedger:
    """A has borrowed 10 against 20 of bonds, and may buy or sell more."""
    ledger = ledger_with(
        (0, 50, 50), ((10, 0), (20, 20), (0, 20)),
        trade("first", A, B, 10), trade("sell", C, A, 4), trade("buy", A, C, 4, bond=1),
        trade("small", A, C, 1, bond=1), haircut=TENTH,
    )  # fmt: skip
    assert ledger.commit(1, ask(ledger, "first")).accepted
    assert owes(ledger, A) == 10
    return ledger


@pytest.mark.parametrize("stops", [True, False])
def test_a_loan_above_the_limit_stands_but_may_not_grow(stops: bool) -> None:
    """At a haircut of 60%, A could borrow only 8 against its 20 of bonds."""
    ledger, refusal = borrower(), Reason.UNFUNDED if stops else Reason.UNBACKED
    before = dict(ledger.state.balances)
    assert ledger.set_terms(2, None if stops else 6000).accepted
    record = ledger.journal[-1]
    assert (record.kind, record.transitions) == (Kind.TERMS, ())
    name = Account(CENTRAL_BANK, "terms", "none" if stops else "6000")
    assert record.lines == ((name, 0),)
    assert {k: v for k, v in ledger.state.balances.items() if k != name} == before
    assert owes(ledger, A) == 10
    assert ledger.commit(2, ask(ledger, "buy")).reason is refusal
    # A swap leaves the loan as it was.
    assert ledger.commit(2, ask(ledger, "sell", "buy")).accepted
    assert owes(ledger, A) == 10
    check(ledger)


def test_what_is_repaid_cannot_be_borrowed_again() -> None:
    """The money from a sale repays the loan at once, so in turn there is none left to buy with."""
    ledger = borrower()
    ledger.set_terms(2, None)
    assert ledger.commit(2, ask(ledger, "sell", "small", mode=Mode.ORDERED)).reason is (
        Reason.UNFUNDED
    )
    assert ledger.commit(2, ask(ledger, "sell")).accepted
    assert owes(ledger, A) == 6
    assert ledger.commit(2, ask(ledger, "small")).reason is Reason.UNFUNDED
    assert ledger.set_terms(3, TENTH).accepted
    assert ledger.commit(3, ask(ledger, "small")).accepted
    assert owes(ledger, A) == 7
    check(ledger)


def test_terms_are_never_easier_than_at_the_opening() -> None:
    ledger = borrower()
    for wrong in (TENTH - 1, 10_000, -1):
        assert ledger.set_terms(2, wrong).reason is Reason.INVALID
    assert ledger.set_terms(2, TENTH).accepted
    assert ledger_with((1, 1), ((1,), (1,))).set_terms(0, 500).reason is Reason.INVALID
    ledger.close()
    assert ledger.set_terms(CUTOFF, None).reason is Reason.CLOSED


def test_a_failure_cancels_what_is_unsettled_and_moves_nothing() -> None:
    ledger = ledger_with(
        (5, 9, 9), ((9,), (9,), (9,)),
        trade("done", A, B, 8), trade("owes", A, B, 3), trade("other", B, C, 2), haircut=TENTH,
    )  # fmt: skip
    ledger.agree(trade("later", C, A, 1, at=0, ready=9))
    ledger.agree(trade("others later", C, B, 1, at=0, ready=9))
    ledger.commit(1, ask(ledger, "done"))
    ledger.seen()
    before = ledger.snapshot(1)
    assert ledger.fail(2, A).accepted
    assert ledger.journal[-1].kind is Kind.FAILURE
    status = ledger.state.status
    assert [status[i] for i in ("done", "owes", "later")] == [
        Status.FINAL, Status.CANCELLED, Status.CANCELLED,
    ]  # fmt: skip
    after = ledger.snapshot(2)
    assert (after.money == before.money).all() and (after.bonds == before.bonds).all()
    assert [t.trade_id for t in after.queue] == ["other"]
    assert after.fresh == 1
    assert owes(ledger, A) == 3
    claims = ("bonds_due_in", "money_owed", "money_due_in", "bonds_owed")
    for account, amount in ledger.state.balances.items():
        if account.name in claims and "participant:0" in (account.entity, account.counterparty):
            assert amount == 0
    assert ledger.state.balances[Account("participant:0", "failed")] == 0
    check(ledger)
    assert ledger.agree(trade("new", A, B, 1, at=3)).reason is Reason.FAILED
    assert ledger.agree(trade("new", B, A, 1, at=3)).reason is Reason.FAILED
    assert ledger.ready(9, "later").reason is Reason.DUPLICATE
    assert ledger.commit(9, ask(ledger, "owes")).reason is Reason.WRONG_STATUS
    assert ledger.fail(9, A).reason is Reason.DUPLICATE
    assert ledger.fail(9, 3).reason is Reason.UNKNOWN
    assert ledger.ready(9, "others later").accepted
    assert ledger.commit(9, ask(ledger, "other")).accepted
    ledger.close()
    assert ledger.fail(CUTOFF, B).reason is Reason.CLOSED
    assert status["others later"] is Status.RESIDUAL
    assert status["owes"] is Status.CANCELLED
    check(ledger)


def test_the_audit_knows_a_cancelled_trade() -> None:
    ledger = ledger_with((9, 9), ((9,), (9,)), trade("t", A, B, 4))
    ledger.state.status["t"] = Status.CANCELLED
    with pytest.raises(SecuritiesAuditError, match="left unsettled"):
        check(ledger)


class BrokenModel(Model):
    """Adds the shocks, in fractions."""

    def __init__(self, money: list[int], bonds: list[list[int]], haircut: int | None) -> None:
        super().__init__(money, bonds, haircut)
        self.first = haircut
        self.failed: set[int] = set()

    def agree(self, t: Trade) -> Reason | None:
        known, bad = t.trade_id in self.terms, bool({t.buyer, t.seller} & self.failed)
        fine = t.amount > 0 and t.buyer != t.seller and max(t.buyer, t.seller) < len(self.money)
        if not self.closed and fine and not known and bad:
            return Reason.FAILED
        return super().agree(t)

    def set_terms(self, haircut: int | None) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if haircut is not None and (self.first is None or haircut < self.first):
            return Reason.INVALID
        self.haircut = haircut
        self.version += 1
        return None

    def fail(self, who: int) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if who >= len(self.money):
            return Reason.UNKNOWN
        if who in self.failed:
            return Reason.DUPLICATE
        self.failed.add(who)
        for name, t in self.terms.items():
            if who in (t.buyer, t.seller) and self.status[name] in ("recognized", "eligible"):
                self.status[name] = "cancelled"
        self.version += 1
        return None

    def commit(self, p: Proposal) -> Reason | None:
        # The first model refuses everything but shortages in the right order.
        money, bonds, haircut = self.money, self.bonds, self.haircut
        status, version = dict(self.status), self.version
        plenty = 10**6
        self.money, self.bonds = [plenty] * len(money), [[plenty] * len(row) for row in bonds]
        reason = super().commit(p)
        self.money, self.bonds = money, bonds
        if reason:
            return reason
        steps = [[i] for i in p.payment_ids] if p.mode is Mode.ORDERED else [list(p.payment_ids)]
        after = moved(money, bonds, [[self.terms[i] for i in s] for s in steps], haircut)
        if isinstance(after, Reason):
            self.status, self.version = status, version
            return after
        self.money, self.bonds = after
        return None

    def close(self) -> Reason | None:
        gone = {k for k, v in self.status.items() if v == "cancelled"}
        reason = super().close()
        self.status |= dict.fromkeys(gone, "cancelled")
        return reason


def could_borrow(row: Sequence[int], haircut: int | None) -> Fraction:
    return Fraction(0) if haircut is None else sum(row) * (1 - Fraction(haircut, 10_000))


def moved(
    money: list[int], bonds: list[list[int]], steps: list[list[Trade]], haircut: int | None
) -> tuple[list[int], list[list[int]]] | Reason:
    """Money and bonds after these steps, or why one cannot be taken. A loan may be up to the
    limit, or, above it, no larger than it was before the step beyond what new bonds would back.
    """
    for step in steps:
        old = money, bonds
        money, bonds = list(money), [list(row) for row in bonds]
        for t in step:
            money[t.buyer] -= t.amount
            money[t.seller] += t.amount
            bonds[t.buyer][t.bond] += t.amount
            bonds[t.seller][t.bond] -= t.amount
        if min(map(min, bonds)) < 0:
            return Reason.UNFUNDED
        for i in range(len(money)):
            over = -money[i] - could_borrow(bonds[i], haircut)
            was = -old[0][i] - could_borrow(old[1][i], haircut)
            if over > max(Fraction(0), was):
                return Reason.UNFUNDED if haircut is None else Reason.UNBACKED
    return money, bonds


def hostile(rng: random.Random, tally: Counter[str]) -> None:
    n, issues = rng.randint(2, 4), rng.randint(1, 3)
    money = [rng.randint(0, rng.choice([1, 20])) for _ in range(n)]
    bonds = [[rng.randint(0, 25) for _ in range(issues)] for _ in range(n)]
    haircut = rng.choice([None, 0, 500, 500, 5000])
    opening = Holdings(tuple(money), tuple(map(tuple, bonds)))
    ledger = SecuritiesLedger(opening, "test", CUTOFF, haircut)
    model = BrokenModel(money, bonds, haircut)
    time, close_at = 0, rng.randint(20, 60)
    for step in range(close_at + 3):
        time = CUTOFF if step >= close_at else time + rng.randint(0, 12)
        before = ledger.version, dict(ledger.state.balances), dict(ledger.state.status)
        owed = [max(0, -x) for x in model.money]
        still = {i: (model.money[i], list(model.bonds[i])) for i in model.failed}
        over = {i for i in range(n) if owed[i] > could_borrow(model.bonds[i], model.haircut)}
        roll = rng.random()
        if step == close_at:
            what, receipt, expected = "close", ledger.close(), model.close()
        elif roll < 0.35:
            buyer, seller = rng.choice([rng.sample(range(n), 2)] * 9 + [[0, 0]])
            t = trade(f"t{step}", buyer, seller, rng.randint(rng.random() > 0.1, 15),
                      rng.randrange(issues), time)  # fmt: skip
            what, receipt, expected = "agree", ledger.agree(t), model.agree(t)
            if receipt.accepted and rng.random() < 0.8:
                assert (ledger.ready(time, t.trade_id).reason, model.ready(t.trade_id)) == (
                    None, None,
                )  # fmt: skip
                receipt = type(receipt)(ledger.version)
        elif roll < 0.40:
            terms = rng.choice([None, 0, 500, 9500, 9500])
            what, receipt = "terms", ledger.set_terms(time, terms)
            expected = model.set_terms(terms)
        elif roll < 0.42:
            who = rng.randrange(n + 1)
            what, receipt, expected = "fail", ledger.fail(time, who), model.fail(who)
        else:
            known = [i for i, x in model.status.items() if x == "eligible" or rng.random() < 0.02]
            batch = rng.sample(known, min(len(known), rng.choice([1, 1, 2, 2, 3, 4])))
            p = Proposal(model.version, "test", tuple(batch), rng.choice(list(Mode)))
            what, receipt, expected = f"commit {p.mode}", ledger.commit(time, p), model.commit(p)
            if receipt.accepted and over & {
                x for i in batch for x in (model.terms[i].buyer, model.terms[i].seller)
            }:
                tally["moved while over the limit"] += 1
        tally[f"{what}: {receipt.reason or 'accepted'}"] += 1
        assert receipt.reason == expected, (step, what)
        if not receipt.accepted:
            after = ledger.version, dict(ledger.state.balances), dict(ledger.state.status)
            assert after == before
        assert ledger.version == receipt.version == model.version
        shown = ledger.snapshot(time)
        assert (shown.money.tolist(), shown.bonds.tolist()) == (model.money, model.bonds)
        assert shown.haircut == model.haircut
        assert ledger.state.status == model.status
        assert {t.trade_id for t in shown.queue} == {
            i for i, x in model.status.items() if x == "eligible"
        }
        for i, (cash, row) in still.items():
            assert (model.money[i], model.bonds[i]) == (cash, row)
        if model.haircut is None and what != "terms":
            assert all(max(0, -x) <= old for x, old in zip(model.money, owed, strict=True))
        check(ledger)
    assert rebuild(loads(dumps(ledger.journal))) == ledger.state


def test_hostile_requests_with_shocks() -> None:
    tally: Counter[str] = Counter()
    for seed in range(800):
        hostile(random.Random(seed), tally)
    seen = {k.split(": ")[-1] for k in tally}
    assert {"accepted", "failed", "invalid", "unknown", "unfunded", "unbacked", "closed"} <= seen
    assert tally["moved while over the limit"] > 50
    assert tally["fail: accepted"] > 300 < tally["terms: accepted"]


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(4))
def test_ten_thousand_hostile_sequences_with_shocks(shard: int) -> None:
    for seed in range(10_000 + 2500 * shard, 10_000 + 2500 * (shard + 1)):
        hostile(random.Random(seed), Counter())


# Choosing trades when some owe too much


def random_shortage(rng: random.Random) -> TradeSnapshot:
    """Some participants owe more than they could borrow now."""
    n, issues = rng.randint(2, 4), rng.randint(1, 2)
    trades = []
    for k in range(rng.randint(1, 8)):
        buyer, seller = rng.sample(range(n), 2)
        trades.append(trade(f"t{k}", buyer, seller, rng.randint(1, 15), rng.randrange(issues), k))
    return shot([rng.randint(-10, 10) for _ in range(n)],
                [[rng.randint(0, 9) for _ in range(issues)] for _ in range(n)],
                *trades, haircut=rng.choice([None, 2000, 8000]))  # fmt: skip


def can_settle(s: TradeSnapshot, chosen: list[Trade], *, in_turn: bool = False) -> bool:
    steps = [[t] for t in chosen] if in_turn else [chosen]
    return not isinstance(moved(s.money.tolist(), s.bonds.tolist(), steps, s.haircut), Reason)


def test_policies_respect_loans_above_the_limit() -> None:
    dropped = short = 0
    for seed in range(400):
        s = random_shortage(random.Random(seed))
        by_id = {t.trade_id: t for t in s.queue}
        in_turn = [by_id[i] for i in OneByOne().propose(s).payment_ids]
        assert can_settle(s, in_turn, in_turn=True)
        for t in s.queue:  # and nothing more could go
            assert t in in_turn or not can_settle(s, [*in_turn, t], in_turn=True)
        rule = [t for t, keep in zip(s.queue, by_rule(s), strict=True) if keep]
        assert can_settle(s, rule)
        for t in s.queue:
            assert t in rule or not can_settle(s, [*rule, t])
        best = 0
        for take in itertools.product((False, True), repeat=len(s.queue)):
            chosen = [t for t, x in zip(s.queue, take, strict=True) if x]
            assert payable(s, take) == can_settle(s, chosen)
            if can_settle(s, chosen):
                best = max(best, sum(t.amount for t in chosen))
        solver = NexusTrades().propose(s)
        assert dict(solver.diagnostics)["value"] == best
        assert can_settle(s, [by_id[i] for i in solver.payment_ids])
        dropped += len(rule) < len(s.queue)
        short += any(
            -cash > could_borrow(row, s.haircut)
            for cash, row in zip(s.money.tolist(), s.bonds.tolist(), strict=True)
        )
    assert min(dropped, short) > 150


def test_the_backup_switches_when_credit_stops() -> None:
    policy = Backup(100)
    trades = trade("a", A, B, 5), trade("b", B, A, 5, bond=1)
    held = [[0, 5], [5, 0]]
    on = shot([5, 0], held, *trades, haircut=350)
    assert policy.propose(on).mode is Mode.ORDERED
    assert policy.propose(on).payment_ids == OneByOne().propose(on).payment_ids
    off = shot([0, 0], held, *trades, haircut=None)
    assert off.time % 100 == 0
    found = policy.propose(off)
    assert (found.payment_ids, found.mode) == (("a", "b"), Mode.SIMULTANEOUS)
    assert found.policy_id == "backup" == policy.propose(on).policy_id
    between = TradeSnapshot(off.version, 101, off.money, off.bonds, off.queue, off.fresh, None)
    assert policy.propose(between).payment_ids == ()


# Whole days against a separate, simpler program


def follow(
    opening: Holdings, trades: list[Trade], every: int, haircut: int | None,
    events: Sequence[Failure | Terms], instead: dict[str, str],
) -> tuple[dict[str, int], set[str], list[int], list[list[int]]]:  # fmt: skip
    """Settled trades, cancelled ones, and what everyone ends with. Tries everything afresh."""
    money, bonds = list(opening.money), [list(row) for row in opening.bonds]
    done: dict[str, int] = {}
    lost: set[str] = set()
    failed: set[int] = set()
    left = sorted(events, key=lambda e: e.time)
    whole = range(0, CUTOFF + 1, every) if every else range(CUTOFF + 1)
    marks = {t.ready_at for t in trades} | {e.time for e in events}
    for time in sorted(set(whole) & marks if not every else marks | set(whole)):
        if time > CUTOFF:
            break
        while left and left[0].time <= time:
            event = left.pop(0)
            if isinstance(event, Terms):
                haircut = event.haircut
                continue
            failed.add(event.who)
            lost |= {
                t.trade_id
                for t in trades
                if t.agreed_at <= event.time
                and t.trade_id not in done
                and event.who in (t.buyer, t.seller)
                and (t.trade_id not in instead or instead[t.trade_id] in lost)
            }
        if every and time % every:
            continue
        queue = [
            t
            for t in trades
            if t.ready_at <= time
            and t.trade_id not in done.keys() | lost
            and (t.trade_id not in instead or instead[t.trade_id] in lost)
        ]
        queue.sort(key=lambda t: (t.ready_at, t.trade_id))
        if every:
            s = shot(money, bonds, *queue, haircut=haircut)
            batch = [t for t, keep in zip(queue, by_rule(s), strict=True) if keep]
            after = moved(money, bonds, [batch], haircut)
            assert not isinstance(after, Reason)
            money, bonds = after
            done |= dict.fromkeys((t.trade_id for t in batch), time)
            continue
        going = True
        while going:
            going = False
            for t in queue:
                if t.trade_id in done:
                    continue
                after = moved(money, bonds, [[t]], haircut)
                if not isinstance(after, Reason):
                    money, bonds = after
                    done[t.trade_id] = time
                    going = True
    return done, lost, money, bonds


def random_shocks(rng: random.Random, people: int, haircut: int | None) -> list[Failure | Terms]:
    out: list[Failure | Terms] = []
    strike = rng.randint(1, 700)
    if rng.random() < 0.6:
        chosen = rng.sample(range(people), rng.choice([1, 1, 2]))
        out += [Failure(strike, who) for who in chosen]
    if haircut is not None and rng.random() < 0.7:
        out.append(Terms(strike, rng.choice([None, 9000])))
        if rng.random() < 0.5:
            out.append(Terms(strike + rng.randint(1, 300), haircut))
    return out


@pytest.mark.parametrize("every", [0, 100])
def test_random_days_with_shocks_match_a_separate_program(every: int) -> None:
    rng, seen = random.Random(77 + every), Counter[str]()
    for _ in range(300):
        opening, trades = random_day(rng)
        haircut = rng.choice([None, 350, 2000])
        events = random_shocks(rng, len(opening.money), haircut)
        failures = [e for e in events if isinstance(e, Failure)]
        instead: dict[str, str] = {}
        if failures:
            strike, gone = failures[0].time, {e.who for e in failures}
            trades = [t for t in trades
                      if t.agreed_at <= strike or not gone & {t.buyer, t.seller}]  # fmt: skip
            alive = sorted(set(range(len(opening.money))) - gone)
            for t in list(trades):
                kept = {t.buyer, t.seller} - gone
                if t.agreed_at <= strike and len(kept) == 1 < len(alive) and rng.random() < 0.7:
                    who = kept.pop()
                    other = rng.choice([x for x in alive if x != who])
                    at = strike + rng.randint(1, 200)
                    new = Trade(f"r{t.trade_id}", *((who, other) if who == t.buyer else
                                (other, who)), t.bond, t.amount, at, at)  # fmt: skip
                    trades.append(new)
                    instead[new.trade_id] = t.trade_id
        policy: TradePolicy = Together() if every else OneByOne()
        times = range(0, CUTOFF + 1, every) if every else None
        run = run_trades(opening, trades, times, CUTOFF, policy, haircut=haircut, shocks=events,
                         stand_ins=instead)  # fmt: skip
        done, lost, money, bonds = follow(opening, trades, every, haircut, events, instead)
        journal, status = run.ledger.journal, run.ledger.state.status
        assert {k: a for k, (a, _) in settled_at(journal).items()} == done
        assert {k for k, x in status.items() if x is Status.CANCELLED} == lost
        last = run.ledger.snapshot(CUTOFF)
        assert (last.money.tolist(), last.bonds.tolist()) == (money, bonds)
        assert rebuild(loads(dumps(journal))) == run.ledger.state
        seen["lost"] += bool(lost)
        seen["replaced"] += any(i in status for i in instead)
        seen["not needed"] += any(i not in status for i in instead)
        seen["dearer"] += any(isinstance(e, Terms) for e in events)
    assert min(seen[x] for x in ("lost", "replaced", "not needed", "dearer")) > 30


def test_a_trade_not_yet_ready_can_be_lost() -> None:
    opening = Holdings((9, 9), ((9,), (9,)))
    run = run_trades(opening, [trade("t", A, B, 1, at=0, ready=50)], None, CUTOFF, OneByOne(),
                     shocks=[Failure(10, B)])  # fmt: skip
    assert run.ledger.state.status == {"t": Status.CANCELLED}


def test_a_shock_prompts_a_decision() -> None:
    """Credit comes back at 50, and what was waiting settles then."""
    opening = Holdings((0, 0), ((0,), (9,)))
    events = [Terms(5, None), Terms(50, 350)]
    run = run_trades(opening, [trade("t", A, B, 0 + 9, at=10)], None, CUTOFF, OneByOne(),
                     haircut=350, shocks=events)  # fmt: skip
    assert settled_at(run.ledger.journal) == {}  # 9 of bonds back less than a loan of 9
    rich = Holdings((1, 0), ((0,), (9,)))
    run = run_trades(rich, [trade("t", A, B, 9, at=10)], None, CUTOFF, OneByOne(),
                     haircut=350, shocks=events)  # fmt: skip
    assert settled_at(run.ledger.journal) == {"t": (50, 50)}


# The days


def test_the_strike_is_the_same_for_every_way_and_within_its_hours() -> None:
    drawn = [strikes_at(1, d) for d in range(3000)]
    assert 3600 <= min(drawn) < 3700 and 28_700 < max(drawn) < 28_800
    assert len(set(drawn)) > 2500
    assert np.mean(drawn) == pytest.approx(16_200, rel=0.03)


@pytest.mark.parametrize("group", [(0,), (0, 1, 2)])
def test_days_after_a_failure(group: tuple[int, ...]) -> None:
    strike, first = 15_000, usual(1, DAY, 1.0)
    plain = without(1, DAY, 1.0, group, strike, None)
    before = [t for t in first.trades if t.agreed_at <= strike]
    trades = plain.day.trades
    assert list(trades[: len(before)]) == before
    assert not plain.stand_ins
    later = [t for t in trades if t.agreed_at > strike]
    assert len(later) == len(trades) - len(before) > 1000
    assert not any({t.buyer, t.seller} & set(group) for t in later)
    # The clients' trades with others go on as they were.
    m = securities.plan()["market"]
    drawn = securities.draw_trades(1, DAY, m["largest"])
    kept = [tuple(r) for r in drawn.tolist() if r[0] > strike and not {r[1], r[2]} & set(group)]
    have = Counter((t.agreed_at, t.buyer, t.seller, t.bond, t.amount) for t in later)
    assert not Counter(kept) - have
    # Every surviving dealer has covered what it agreed, lost trades included, at the next hour.
    for end in (18_000, 21_600):
        position = np.zeros((19, 64), dtype=np.int64)
        for t in trades:
            covers = t.agreed_at == end and max(t.buyer, t.seller) >= 19 and t.amount <= 25_000
            if t.agreed_at < end or covers:
                if t.buyer < 19:
                    position[t.buyer, t.bond] += t.amount
                if t.seller < 19:
                    position[t.seller, t.bond] -= t.amount
        alive = [i for i in range(19) if i not in group]
        assert np.count_nonzero(position[alive]) <= 3  # a client's own trade in that very second
    assert plain.day.opening.money[:19] == first.opening.money[:19]
    assert plain.day.opening.bonds[:19] == first.opening.bonds[:19]


def test_stand_ins_and_what_clients_hold() -> None:
    strike = 15_000
    for wait, at in ((0, 15_001), (3600, 18_600)):
        broken = without(1, DAY, 1.0, (0, 1), strike, wait)
        by_id = {t.trade_id: t for t in broken.day.trades}
        lost = {
            t.trade_id
            for t in broken.day.trades
            if t.agreed_at <= strike
            and len({t.buyer, t.seller} & {0, 1}) == 1
            and min({t.buyer, t.seller} - {0, 1}) < 19
        }
        assert set(broken.stand_ins.values()) == lost
        assert len(broken.stand_ins) == len(lost) > 50
        for new, old in broken.stand_ins.items():
            a, b = by_id[new], by_id[old]
            assert (a.bond, a.amount, a.agreed_at, a.ready_at) == (b.bond, b.amount, at, at)
            dealer = ({b.buyer, b.seller} - {0, 1}).pop()
            assert (a.buyer == dealer) == (b.buyer == dealer)
            assert dealer in (a.buyer, a.seller)
            assert max(a.buyer, a.seller) >= 19 > min(a.buyer, a.seller)
        # Clients could pay and deliver every trade of theirs, whatever settles first.
        money = np.array(broken.day.opening.money)
        bonds = np.array(broken.day.opening.bonds)
        for t in broken.day.trades:
            money[t.buyer] -= t.amount
            bonds[t.seller, t.bond] -= t.amount
        assert money[19:].min() >= 0 and bonds[19:].min() >= 0


def test_scarcity_reaches_the_broken_days() -> None:
    poor = without(1, DAY, 0.333333, (0,), 15_000, None).day.opening
    rows = np.zeros((0, 5), dtype=np.int64)
    assert poor.money[:19] == holdings(rows, 0.333333).money[:19]


# What the study reads


def test_damage_by_hand() -> None:
    """A fails at 100. It had bought 10 from B and sold 4 of the same bond to B, neither settled.
    C sold B 6, which settles at 150. B sold C 5 at 120, which never does."""
    opening = Holdings((0, 50, 50), ((9,), (0,), (6,)))
    trades = [
        trade("a", A, B, 10, at=10), trade("b", B, A, 4, at=20), trade("c", B, C, 6, at=30),
        trade("d", C, B, 5, at=120), trade("e", B, C, 2, at=100, bond=0),
    ]  # fmt: skip
    ledger = SecuritiesLedger(opening, "test", CUTOFF)
    for t in trades[:3]:
        ledger.agree(t)
    ledger.fail(100, A)
    for t in (trades[4], trades[3]):
        ledger.agree(t)
    ledger.ready(150, "c")
    ledger.commit(150, ask(ledger, "c"))
    ledger.close()
    never = trade("never agreed", B, C, 99, at=200)
    found = damage([*trades, never], ledger.journal, 100, CUTOFF, {A})
    assert (found.value, found.unsettled) == (13, 7)
    assert (found.others_value, found.others_unsettled) == (13, 7)
    assert found.value_after == 7
    assert found.waited_after == 6 * 50 + 5 * 880 + 2 * 900
    assert found.delay_after == pytest.approx((300 + 4400 + 1800) / (6 * 900 + 4400 + 1800))
    assert (found.open_trades, found.open_value) == (2, 14)
    assert (found.sold, found.bought) == (6, 0)  # B's 10 less 4
    # With nobody failing, the group only marks whose trades the others' damage leaves out.
    calm = SecuritiesLedger(opening, "test", CUTOFF)
    for t in trades[:3]:
        calm.agree(t)
    for t in trades[:3]:
        calm.ready(50, t.trade_id)
    calm.commit(60, ask(calm, "c"))
    calm.close()
    found = damage(trades[:3], calm.journal, 100, CUTOFF, {A})
    assert (found.value, found.unsettled) == (20, 14)
    assert (found.others_value, found.others_unsettled) == (6, 0)
    assert found.waited_after == 14 * 900
    assert (found.open_value, found.sold, found.bought, found.value_after) == (0, 0, 0, 0)


def test_what_others_bought_and_sold_is_net_only_within_a_bond() -> None:
    ledger = SecuritiesLedger(Holdings((9, 9, 9), ((9, 9), (9, 9), (9, 9))), "test", CUTOFF)
    trades = [trade("a", A, B, 5), trade("b", B, A, 3, bond=1), trade("c", C, A, 2),
              trade("d", A, C, 1, bond=1)]  # fmt: skip
    for t in trades:
        ledger.agree(t)
    trades.append(trade("e", B, C, 1))
    ledger.agree(trades[-1])
    ledger.fail(1, A)
    found = damage(trades, ledger.journal, 1, CUTOFF, {A})
    assert (found.sold, found.bought, found.open_value) == (6, 5, 11)


def test_what_the_lender_could_lose() -> None:
    """A owes 90 against bonds worth 95, so a fall of 10% leaves 85.5 and one of 20% leaves 76."""
    ledger = ledger_with((5, 0), ((0,), (95,)), trade("t", A, B, 95), haircut=500)
    ledger.commit(1, ask(ledger, "t"))
    assert lender_losses(ledger)["failed_loan"] == 0  # nobody has failed
    ledger.fail(2, A)
    ledger.fail(2, B)
    assert lender_losses(ledger) == {
        "failed_loan": 90, "lender_2": 0, "lender_5": 0,
        "lender_10": pytest.approx(4.5), "lender_20": pytest.approx(14),
    }  # fmt: skip


def test_shocks_follow_the_cell() -> None:
    base: dict[str, Any] = {"seed": 1, "day": 1, "policy": ONE, "credit": True}
    both = Cell(**base, outage=36_000, group="three", fails=True)
    assert shocks(both, 7000, 36_000) == [
        Failure(7000, 0), Failure(7000, 1), Failure(7000, 2), Terms(7000, None),
    ]  # fmt: skip
    assert shocks(Cell(**base, outage=1800), 7000, 36_000) == [
        Terms(7000, None), Terms(8800, 350),
    ]  # fmt: skip
    assert shocks(Cell(**base, haircut=HALF), 7, 36_000) == [Terms(7, HALF)]
    assert shocks(Cell(**base, group="middle"), 7, 36_000) == []
    fails = Cell(**base, group="middle", fails=True)
    assert shocks(fails, 7, 36_000) == [Failure(7, 9)]
    for wrong in ({"credit": False, "outage": 1}, {"outage": 1, "haircut": HALF}, {"fails": True},
                  {"replace": 0}, {"credit": False, "haircut": HALF}):  # fmt: skip
        with pytest.raises(ValueError, match=r"credit|group"):
            shocks(Cell(**(base | wrong)), 7, 36_000)
    with pytest.raises(ValueError, match="batches"):
        run_cell(Cell(1, DAY, SIMPLE))


def test_keys_tell_every_cell_apart() -> None:
    first: dict[str, Any] = {"seed": 1, "day": 1, "policy": ONE}
    changes: dict[str, Any] = {
        "seed": 2, "day": 3, "policy": SIMPLE, "every": 5, "credit": True, "outage": 5,
        "haircut": 5, "group": "middle", "fails": True, "replace": 5, "scarce": 5.0,
    }  # fmt: skip
    assert list(changes) == list(Cell.__slots__)
    keys = {Cell(**(first | {name: value})).key for name, value in changes.items()}
    assert len(keys | {Cell(**first).key}) == 12


def test_without_a_shock_a_day_is_that_of_phase_13() -> None:
    for policy, every, credit in ((ONE, 0, True), (SIMPLE, 600, False)):
        ours = run_cell(Cell(1, DAY, policy, every, credit, group="largest"))
        theirs = securities.run_cell(securities.Cell(1, DAY, policy, every, credit))
        for name in ("journal", "value", "peak", "in_use", "unpaid", "decisions"):
            assert ours[name] == theirs[name]
        assert ours["value"] - ours["unsettled"] == theirs["settled_value"]
        assert ours["open_value"] == ours["failed_loan"] == 0
        assert ours["others_value"] < ours["value"]


def test_a_cell_runs_the_day_it_describes(monkeypatch: pytest.MonkeyPatch) -> None:
    class Asked(Exception):
        pass

    def tell(*args: Any, **kwargs: Any) -> TradeRun:  # noqa: ANN401
        raise Asked(args, kwargs)

    def asked(**changes: Any) -> tuple[Any, Any]:  # noqa: ANN401
        cell: dict[str, Any] = {"seed": 1, "day": DAY, "policy": ONE, "credit": True}
        with pytest.raises(Asked) as found:
            run_cell(Cell(**(cell | changes)))
        args, kwargs = found.value.args
        return args, kwargs

    monkeypatch.setattr("study.shocks.run_trades", tell)
    strike = strikes_at(1, DAY)
    args, kwargs = asked(outage=1800, scarce=3.0)
    assert args[0] == usual(1, DAY, 3.0).opening != usual(1, DAY, 1.0).opening
    assert kwargs["shocks"] == [Terms(strike, None), Terms(strike + 1800, 350)]
    assert (kwargs["haircut"], kwargs["stand_ins"]) == (350, {})
    assert asked(credit=False)[1]["haircut"] is None
    for wait in (-1, 0, 3600):
        args, kwargs = asked(group="middle", fails=True, replace=wait, scarce=3.0)
        want = without(1, DAY, 3.0, (9,), strike, None if wait < 0 else wait)
        assert (args[0], args[1], kwargs["stand_ins"]) == (
            want.day.opening, want.day.trades, want.stand_ins,
        )  # fmt: skip
        assert bool(kwargs["stand_ins"]) == (wait >= 0)
    times = asked(policy=BACKUP, every=120)[0][2]
    assert times == sorted(times)
    assert set(times) == {*range(0, 36_001, 120), *(t.ready_at for t in usual(1, DAY, 1.0).trades)}


def test_nothing_changes_before_the_strike(monkeypatch: pytest.MonkeyPatch) -> None:
    """Up to the strike the journals are the same record by record, but for what clients hold."""
    kept = []

    def keep(*args: Any, **kwargs: Any) -> TradeRun:  # noqa: ANN401
        run = run_trades(*args, **kwargs)
        kept.append(run.ledger.journal)
        return run

    monkeypatch.setattr("study.shocks.run_trades", keep)
    strike = strikes_at(1, DAY)
    for policy, every in ((ONE, 0), (SIMPLE, 600)):
        kept.clear()
        run_cell(Cell(1, DAY, policy, every, True))
        run_cell(Cell(1, DAY, policy, every, True, outage=36_000))
        run_cell(Cell(1, DAY, policy, every, True, group="largest", fails=True))
        early = [[r for r in journal if r.time < strike] for journal in kept]
        assert early[0] == early[1]
        assert early[0][1:] == early[2][1:]
        assert len(early[0]) > 1000
        kinds = [Counter(r.kind for r in journal) for journal in kept]
        assert [k[Kind.TERMS] for k in kinds] == [0, 1, 0]
        assert [k[Kind.FAILURE] for k in kinds] == [0, 0, 1]
        assert all(
            r.time == strike for j in kept for r in j if r.kind in (Kind.TERMS, Kind.FAILURE)
        )


def test_the_backup_on_a_real_day() -> None:
    calm = run_cell(Cell(1, DAY, BACKUP, 120, True))
    alone = run_cell(Cell(1, DAY, ONE, 0, True))
    assert calm["waited_after"] == alone["waited_after"]
    saved = run_cell(Cell(1, DAY, BACKUP, 120, True, outage=36_000))
    stuck = run_cell(Cell(1, DAY, ONE, 0, True, outage=36_000))
    assert saved["waited_after"] < stuck["waited_after"]


# The study


def test_the_arms_are_those_in_the_plan() -> None:
    main, varied = shocks_study.main_arms(), shocks_study.varied_arms()
    assert len(main) == len(set(main)) == 18
    assert len(varied) == len(set(varied)) == 60
    assert not set(main) & set(varied)
    assert [tuple(h) for h in shocks_study.ways()] == [
        (ONE, 0, True), (SIMPLE, 120, True), (SIMPLE, 120, False),
        (SIMPLE, 3600, True), (SIMPLE, 3600, False), (SIMPLE, 36_000, False),
    ]  # fmt: skip
    assert shocks_study.stop() == What(outage=36_000)
    assert shocks_study.both() == What(outage=36_000, fails=True)
    whats = {what for _, what in varied}
    assert {w.outage for w in whats} == {0, 1800, 3600, 7200, 36_000}
    assert {w.haircut for w in whats} == {0, 2000, 5000}
    assert {w.replace for w in whats} == {-1, 0, 3600}
    assert {w.scarce for w in whats} == {0.333333, 1.0, 3.0}
    assert {w.group for w in whats} == {"largest", "middle", "three"}
    for arms in (main, varied):
        for how, what in arms:  # every one can be run
            shocks(Cell(1, 1, *how, **what._asdict()), 7000, 36_000)


def test_verdicts() -> None:
    def i(low: float, high: float) -> Interval:
        return Interval((low + high) / 2, low, high)

    m = shocks_study
    assert "is fragile" in m.fragile(i(0.06, 0.2))
    assert "not fragile" in m.fragile(i(-0.04, 0.04))
    assert [m.fragile(x) for x in (i(0.04, 0.06), i(-0.06, 0.0))] == ["Inconclusive"] * 2
    assert m.spreads(i(0.0, 0.009)) == "The failure is contained"
    assert m.spreads(i(0.011, 0.02)) == "The failure spreads"
    assert m.spreads(i(0.009, 0.011)) == "Inconclusive"
    assert "more dangerous" in m.dangerous(i(0.011, 0.02))
    assert "safer" in m.dangerous(i(-0.02, -0.011))
    assert m.dangerous(i(-0.009, 0.009)) == "No material difference"
    assert [m.dangerous(x) for x in (i(0.0, 0.011), i(-0.011, 0.0))] == ["Inconclusive"] * 2


def test_the_whole_study_on_made_up_rows(tmp_path: Path) -> None:
    """Every figure in the tests and tables, worked out again from rows that are easy to tell
    apart."""
    rng, tables = random.Random(3), []
    for arms, days in ((shocks_study.main_arms(), 4), (shocks_study.varied_arms(), 2)):
        rows = []
        for d in range(days):
            for how, what in arms:
                value = rng.randint(900, 1000) * 1000
                row = {"day": d, **how._asdict(), **what._asdict(), "value": value,
                       "others_value": value - 1000 * rng.randint(1, 50)}  # fmt: skip
                bad = 0.2 if what.fails or what.outage else 0.02
                row |= {
                    x: int(value * bad * rng.random()) for x in ("unsettled", "others_unsettled")
                }
                row |= {x: rng.randint(1, 9) * 10**6
                        for x in ("value_after", "waited_after", "open_value", "sold")}  # fmt: skip
                row |= {"delay_after": rng.random(), "failed_loan": rng.randint(0, 10**6)}
                row |= {"lender_10": rng.randint(0, 9999), "lender_20": rng.randint(0, 99_999)}
                rows.append(row)
        tables.append(rows)
    reaction_retest.save_tables(tmp_path, tables, "x", {"plan": plan()})
    lines = shocks_study.write(tmp_path).read_text().splitlines()

    def pick(how: How, what: What, few: bool = False) -> list[dict[str, float]]:
        for rows in tables:
            found = [r for r in rows if all(r[k] == v for k, v in
                     (how._asdict() | what._asdict()).items())]  # fmt: skip
            if found:
                return found[:2] if few else found
        raise AssertionError

    def mean(xs: Sequence[float]) -> float:
        return sum(xs) / len(xs)

    def left(how: How, what: What, few: bool = False, who: str = "others_") -> float:
        return 100 * mean([r[who + "unsettled"] / r[who + "value"] for r in pick(how, what, few)])

    def cells(start: str, nth: int = 0) -> list[str]:
        return [x for x in lines if x.startswith(f"| {start}")][nth].strip("| ").split(" | ")

    def near(shown: str, want: float) -> None:
        number = shown.split(" (")[0].strip("£%bnm").replace(",", "")
        digits = len(number.partition(".")[2])
        assert float(number) == pytest.approx(want, abs=0.51 * 10**-digits), (shown, want)

    def delay(how: How, what: What, few: bool = False) -> float:
        return mean([r["delay_after"] for r in pick(how, what, few)])

    def minutes(how: How, what: What) -> float:
        rows = pick(how, what)
        return sum(r["waited_after"] for r in rows) / sum(r["value_after"] for r in rows) / 60

    one, often, last = shocks_study.compared()
    stop, both = shocks_study.stop(), shocks_study.both()
    near(cells("1. ")[1], 100 * (1 - delay(often, stop) / delay(one, stop)))
    near(cells("2. ")[1], left(often, FAILURE) - left(often, CALM))
    near(cells("3. ")[1],
         left(one, both) - left(one, CALM) - left(last, FAILURE) + left(last, CALM))  # fmt: skip
    assert "4 days. Intervals at 98.3%." in lines
    for how in shocks_study.ways():
        found, costs = cells(shocks_study.named(how)), cells(shocks_study.named(how), 1)
        near(found[1], left(how, CALM, who=""))
        near(found[3], left(how, FAILURE) - left(how, CALM))
        near(found[5], minutes(how, CALM))
        near(found[7], mean([r["open_value"] for r in pick(how, FAILURE)]) / 1e6)
        if how.credit:
            near(found[2], left(how, stop, who=""))
            near(found[4], left(how, both) - left(how, CALM))
            near(found[6], minutes(how, stop))
            near(costs[5], max(r["failed_loan"] for r in pick(how, FAILURE)) / 1e3)
        else:
            assert (found[2], found[4], found[6], costs[5]) == ("", "", "", "")
        sold = [r["sold"] for r in pick(how, FAILURE)]
        for shown, fall in zip(costs[1:4], (2, 5, 10), strict=True):
            near(shown, fall / 100 * mean(sold) / 1e3)
        near(costs[4], max(sold) / 10 / 1e3)
        near(costs[6], max(max(r["lender_10"], r["lender_20"]) for r in pick(how, FAILURE)) / 1e3)
    names = []
    for what in [stop, *shocks_study.terms_variations()]:
        names.append(shocks_study.setting(what))
        found = cells(names[-1] + " |")
        assert found[1] == ("4" if what == stop else "2")
        near(found[2], minutes(one, what))
        near(found[3], minutes(often, what))
        near(found[4], 100 * (1 - delay(often, what) / delay(one, what)))
        near(found[5], left(one, what, who=""))
        near(found[6], left(often, what, who=""))
    assert len(set(names)) == 9
    names.clear()
    for what in [FAILURE, *shocks_study.failure_variations()]:
        names.append(shocks_study.setting(what))
        found = cells(names[-1] + " |", -1)
        few, before = what != FAILURE, shocks_study.calm(what)
        assert found[1] == ("2" if few else "4")
        for k, how in enumerate((one, often, last)):
            near(found[2 + k], left(how, what) - left(how, before, few))
            near(found[7 + k], mean([r["open_value"] for r in pick(how, what)]) / 1e6)
        for k, how in enumerate((one, often)):
            twice = what._replace(outage=36_000)
            near(found[5 + k], left(how, twice) - left(how, before, few))
    assert len(set(names)) == 7
    text = next(x for x in lines if x.startswith("On 2 days, settling one by one"))
    spare = shocks_study.backup()
    near(text.split(" leaves ")[1].split(" ")[0], left(spare, stop, who=""))
    near(text.split(", against ")[1].split(" ")[0], left(one, stop, True, ""))
    near(text.split("cut by ")[1], 100 * (1 - delay(spare, stop) / delay(one, stop, True)))
    near(text.split("the cut is ")[1], 100 * (1 - delay(spare, stop) / delay(often, stop, True)))
    near(text.split("damage is ")[1], left(spare, both) - left(one, CALM, True))
    rows = runner.read_rows(tmp_path / "days.csv")
    with pytest.raises(ValueError, match="twice"):
        shocks_study.by_arm([*rows, rows[0]])
    with pytest.raises(ValueError, match="same days"):
        shocks_study.by_arm(rows[:-1])


@pytest.mark.gate
def test_the_whole_study_on_one_real_day(tmp_path: Path) -> None:
    with shocks_lab(tmp_path / "lab", 4) as lab:
        assert isinstance(lab, Lab)
        tables = shocks_study.run(lab, 1, DAY, 1, 1)
    assert [len(t) for t in tables] == [18, 60]
    reaction_retest.save_tables(tmp_path / "out", tables, "x", {"plan": plan()})
    assert "nan" not in shocks_study.write(tmp_path / "out").read_text()
