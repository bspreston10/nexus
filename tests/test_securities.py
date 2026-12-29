"""Bond trades: the ledger, the policies that choose, the days, and what the study reads."""

import itertools
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pytest

from contract import Mode, Proposal, Reason
from contract.trades import Trade, TradePolicy, TradeSnapshot, cost, room
from gaia.journal import Account, Kind, Status, dumps, fingerprint, loads, rebuild
from gaia.securities import (
    Holdings,
    SecuritiesAuditError,
    SecuritiesLedger,
    TradeRun,
    audit,
    run_trades,
)
from nexus.trades import NexusTrades, OneByOne, Together, by_rule, payable
from study import reaction_retest, runner, securities, securities_study
from study.securities import (
    APART,
    ONE,
    SIMPLE,
    SOLVER,
    Cell,
    TradeDay,
    apart,
    bond_shares,
    covering,
    dealer_shares,
    draw_trades,
    lending,
    make,
    outcome,
    plan,
    run_cell,
    securities_lab,
    settled_at,
    sizes,
)
from study.stats import Interval

CUTOFF = 1000
A, B, C = 0, 1, 2
TENTH = 1000  # a haircut of 10%


def trade(name: str, buyer: int, seller: int, amount: int, bond: int = 0, at: int = 0,
          ready: int | None = None) -> Trade:  # fmt: skip
    return Trade(name, buyer, seller, bond, amount, at, at if ready is None else ready)


def ledger_with(
    money: tuple[int, ...],
    bonds: tuple[tuple[int, ...], ...],
    *trades: Trade,
    haircut: int | None = None,
) -> SecuritiesLedger:
    ledger = SecuritiesLedger(Holdings(money, bonds), "test", CUTOFF, haircut)
    for t in trades:
        assert ledger.agree(t).accepted
        assert ledger.ready(t.ready_at, t.trade_id).accepted
    return ledger


def ask(ledger: SecuritiesLedger, *ids: str, mode: Mode = Mode.SIMULTANEOUS) -> Proposal:
    return Proposal(ledger.version, "test", ids, mode)


def check(ledger: SecuritiesLedger) -> None:
    audit(ledger.state, ledger.opening, ledger.trades, ledger.haircut)


def balance(ledger: SecuritiesLedger, who: int, name: str, other: str = "") -> int:
    return ledger.state.balances.get(Account(f"participant:{who}", name, other), 0)


# The ledger


def test_bonds_and_money_move_in_one_record() -> None:
    ledger = ledger_with((10, 0), ((0,), (8,)), trade("t", A, B, 8))
    assert balance(ledger, A, "bonds_due_in", "participant:1") == 8
    assert balance(ledger, A, "money_owed", "participant:1") == -8
    check(ledger)
    assert ledger.commit(5, ask(ledger, "t")).accepted
    settled, final = ledger.journal[-2:]
    assert (settled.kind, final.kind) == (Kind.SETTLEMENT, Kind.FINALITY)
    moved = {account.name for account, _ in settled.lines}
    assert {"bonds", "money", "reserve_accounts", "held_for"} <= moved
    assert (balance(ledger, A, "money"), balance(ledger, A, "bonds", "bond:0")) == (2, 8)
    assert (balance(ledger, B, "money"), balance(ledger, B, "bonds", "bond:0")) == (8, 0)
    assert ledger.state.status["t"] is Status.FINAL
    check(ledger)
    # Whatever moves bonds between participants moves as much money the other way.
    for record in ledger.journal[1:]:
        net: Counter[str] = Counter()
        for account, amount in record.lines:
            if account.name in ("bonds", "money"):
                net[account.entity] += amount
        assert not any(net.values())


def test_credit_lends_the_shortfall_and_takes_it_back_from_the_first_money() -> None:
    """A holds 1 and buys 10, so it borrows 9, just backed at 10%. It then sells 4 and owes 5."""
    trades = trade("t", A, B, 10), trade("s", B, A, 4), trade("u", B, A, 6)
    ledger = ledger_with((1, 9), ((0,), (10,)), *trades, haircut=TENTH)
    assert ledger.commit(1, ask(ledger, "t")).accepted
    borrowed = Account("participant:0", "borrowing", "central_bank")
    assert ledger.state.balances[borrowed] == -9
    assert ledger.snapshot(1).money.tolist() == [-9, 19]
    check(ledger)
    assert ledger.commit(2, ask(ledger, "s")).accepted
    assert (ledger.state.balances[borrowed], balance(ledger, A, "money")) == (-5, 0)
    assert ledger.commit(3, ask(ledger, "u")).accepted
    assert (ledger.state.balances[borrowed], balance(ledger, A, "money")) == (0, 1)
    check(ledger)
    found = lending(ledger.journal, CUTOFF)
    assert found == {"peak": 9, "in_use": 9 * 1 + 5 * 1, "unpaid": 0}


def test_a_loan_left_at_the_close_is_counted_until_then() -> None:
    ledger = ledger_with((1, 0), ((0,), (10,)), trade("t", A, B, 10), haircut=TENTH)
    assert ledger.commit(400, ask(ledger, "t")).accepted
    assert lending(ledger.journal, CUTOFF) == {"peak": 9, "in_use": 9 * 600, "unpaid": 9}


@pytest.mark.parametrize(("money", "accepted"), [(1, True), (0, False)])
def test_the_haircut_must_come_from_somewhere(money: int, accepted: bool) -> None:
    ledger = ledger_with((money, 0), ((0,), (10,)), trade("t", A, B, 10), haircut=TENTH)
    receipt = ledger.commit(1, ask(ledger, "t"))
    assert receipt.reason == (None if accepted else Reason.UNBACKED)


def test_other_bonds_back_a_loan_too() -> None:
    ledger = ledger_with((0, 0), ((0, 10), (10, 0)), trade("t", A, B, 10), haircut=5000)
    assert ledger.commit(1, ask(ledger, "t")).accepted
    check(ledger)


def test_a_batch_settles_what_no_single_trade_could() -> None:
    """A buys bond 0 from B, B buys bond 1 from C, C buys bond 0 from A. Nobody has money."""
    trades = trade("p", A, B, 5), trade("q", B, C, 5, bond=1), trade("r", C, A, 5)
    holdings = (0, 0, 0), ((0, 0), (5, 0), (0, 5))
    for mode, ok in ((Mode.SIMULTANEOUS, True), (Mode.ORDERED, False)):
        ledger = ledger_with(*holdings, *trades)
        assert ledger.commit(1, ask(ledger, "p", "q", "r", mode=mode)).accepted == ok
        check(ledger)


@pytest.mark.parametrize(
    ("ids", "reason"),
    [
        ((), Reason.EMPTY),
        (("t", "t"), Reason.DUPLICATE),
        (("x",), Reason.UNKNOWN),
        (("done",), Reason.WRONG_STATUS),
        (("early",), Reason.WRONG_STATUS),
        (("dear",), Reason.UNFUNDED),
        (("bare",), Reason.UNFUNDED),
        (("t", "bare"), Reason.UNFUNDED),
    ],
)
def test_bad_batches_are_refused_and_change_nothing(ids: tuple[str, ...], reason: Reason) -> None:
    trades = [trade("done", A, B, 1), trade("t", A, B, 5), trade("dear", A, B, 12),
              trade("bare", B, A, 3, bond=1)]  # fmt: skip
    ledger = ledger_with((10, 9), ((0, 2), (20, 0)), *trades)
    assert ledger.agree(trade("early", A, B, 1, ready=500)).accepted
    assert ledger.commit(0, ask(ledger, "done")).accepted
    before = fingerprint(ledger.journal)
    assert ledger.commit(1, ask(ledger, *ids)).reason is reason
    assert fingerprint(ledger.journal) == before
    assert ledger.commit(1, ask(ledger, "t")).accepted


def test_who_may_ask_and_when() -> None:
    ledger = ledger_with((9, 0), ((0,), (9,)), trade("t", A, B, 5))
    good = ask(ledger, "t")
    assert (
        ledger.commit(1, Proposal(good.snapshot_version - 1, "test", ("t",), good.mode)).reason
        is Reason.STALE
    )
    wrong = Proposal(good.snapshot_version, "thief", ("t",), good.mode)
    assert ledger.commit(1, wrong).reason is Reason.UNAUTHORIZED
    assert ledger.ready(1, "t").reason is Reason.DUPLICATE
    assert ledger.ready(1, "x").reason is Reason.UNKNOWN
    assert ledger.agree(trade("t", A, B, 5, at=1)).reason is Reason.DUPLICATE
    assert ledger.close().accepted
    assert ledger.commit(CUTOFF, ask(ledger, "t")).reason is Reason.CLOSED
    assert ledger.agree(trade("u", A, B, 5, at=CUTOFF)).reason is Reason.CLOSED
    assert ledger.close().reason is Reason.CLOSED
    assert ledger.state.status["t"] is Status.RESIDUAL
    check(ledger)


@pytest.mark.parametrize(
    "bad",
    [
        trade("", A, B, 1),
        trade("t", A, A, 1),
        trade("t", A, 2, 1),
        trade("t", -1, B, 1),
        trade("t", A, B, 0),
        trade("t", A, B, -1),
        trade("t", A, B, 1.0),  # type: ignore[arg-type]
        trade("t", A, B, 1, bond=1),
        trade("t", A, B, 1, at=5, ready=4),
    ],
)
def test_bad_trades_are_refused(bad: Trade) -> None:
    ledger = SecuritiesLedger(Holdings((1, 1), ((1,), (1,))), "test", CUTOFF)
    assert ledger.agree(bad).reason is Reason.INVALID


def test_holdings_and_haircuts_must_make_sense() -> None:
    for money, bonds in (((1,), ((1,),)), ((1, 1), ((1,),)), ((1, 1), ((1,), (1, 1))),
                         ((1, 1), ((), ())), ((1, -1), ((1,), (1,))),
                         ((1, 1), ((1,), (-1,)))):  # fmt: skip
        with pytest.raises(ValueError, match=r"need|must"):
            Holdings(money, bonds)
    for haircut in (-1, 10_000):
        with pytest.raises(ValueError, match="haircut"):
            SecuritiesLedger(Holdings((1, 1), ((1,), (1,))), "test", CUTOFF, haircut)


def test_snapshots_cannot_be_written_to() -> None:
    snapshot = ledger_with((1, 1), ((1,), (1,))).snapshot(0)
    with pytest.raises(ValueError, match="read-only"):
        snapshot.money[0] = 5
    with pytest.raises(ValueError, match="read-only"):
        snapshot.bonds[0, 0] = 5


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({("participant:0", "money", ""): 1, ("participant:0", "equity", ""): -1}, "money"),
        ({("participant:0", "bonds", "bond:0"): 1, ("participant:0", "equity", ""): -1}, "bond 0"),
        ({("participant:0", "money", ""): 1}, "out of balance"),
        ({("participant:0", "bonds_due_in", "participant:1"): 1,
          ("participant:0", "equity", ""): -1}, "other side"),
        ({("participant:0", "bonds_due_in", "participant:1"): 1,
          ("participant:0", "money_owed", "participant:1"): -1,
          ("participant:1", "money_due_in", "participant:0"): 1,
          ("participant:1", "bonds_owed", "participant:0"): -1}, "left unsettled"),
        ({("participant:0", "money", ""): 5, ("participant:0", "borrowing", "central_bank"): -5,
          ("central_bank", "loans", "participant:0"): 5,
          ("central_bank", "reserve_accounts", "participant:0"): -5}, "does not need"),
        ({("participant:0", "money", ""): -9, ("participant:0", "equity", ""): 9,
          ("central_bank", "reserve_accounts", "participant:0"): 9,
          ("central_bank", "securities", ""): -9}, "money appeared or vanished"),
        ({("depository:0", "global_note", ""): 1, ("depository:0", "held_for", "ghost"): -1},
         "bond 0 appeared or vanished"),
    ],
)  # fmt: skip
def test_the_audit_catches(changes: dict[tuple[str, str, str], int], message: str) -> None:
    ledger = ledger_with((9, 9), ((9,), (9,)), trade("t", A, B, 4), haircut=0)
    check(ledger)
    for account, amount in changes.items():
        ledger.state.balances[Account(*account)] += amount
    with pytest.raises(SecuritiesAuditError, match=message):
        check(ledger)


def test_the_audit_catches_a_loan_without_enough_bonds() -> None:
    ledger = ledger_with((1, 0), ((0,), (10,)), trade("t", A, B, 10), haircut=TENTH)
    assert ledger.commit(1, ask(ledger, "t")).accepted
    with pytest.raises(SecuritiesAuditError, match="without enough"):
        audit(ledger.state, ledger.opening, ledger.trades, TENTH + 1)


# Hostile requests against a separate model


class Model:
    """Predicts every receipt with its own arithmetic."""

    def __init__(self, money: list[int], bonds: list[list[int]], haircut: int | None) -> None:
        self.money, self.bonds, self.haircut = money, bonds, haircut
        self.terms: dict[str, Trade] = {}
        self.status: dict[str, str] = {}
        self.version, self.closed = 1, False

    def agree(self, t: Trade) -> Reason | None:
        n = len(self.money)
        if self.closed:
            return Reason.CLOSED
        if t.amount < 1 or t.buyer == t.seller or max(t.buyer, t.seller) >= n:
            return Reason.INVALID
        if t.trade_id in self.terms:
            return Reason.DUPLICATE
        self.terms[t.trade_id], self.status[t.trade_id] = t, "recognized"
        self.version += 1
        return None

    def ready(self, name: str) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if name not in self.terms:
            return Reason.UNKNOWN
        if self.status[name] != "recognized":
            return Reason.DUPLICATE
        self.status[name] = "eligible"
        self.version += 1
        return None

    def commit(self, p: Proposal) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if p.snapshot_version != self.version:
            return Reason.STALE
        if p.policy_id != "test":
            return Reason.UNAUTHORIZED
        if not p.payment_ids:
            return Reason.EMPTY
        if len(set(p.payment_ids)) < len(p.payment_ids):
            return Reason.DUPLICATE
        if set(p.payment_ids) - self.terms.keys():
            return Reason.UNKNOWN
        if any(self.status[i] != "eligible" for i in p.payment_ids):
            return Reason.WRONG_STATUS
        money, bonds = list(self.money), [list(row) for row in self.bonds]
        for k, name in enumerate(p.payment_ids):
            t = self.terms[name]
            money[t.buyer] -= t.amount
            money[t.seller] += t.amount
            bonds[t.buyer][t.bond] += t.amount
            bonds[t.seller][t.bond] -= t.amount
            if p.mode is Mode.SIMULTANEOUS and k < len(p.payment_ids) - 1:
                continue
            if min(map(min, bonds)) < 0:
                return Reason.UNFUNDED
            if self.haircut is None and min(money) < 0:
                return Reason.UNFUNDED
            if self.haircut is not None and any(
                -cash > sum(row) * (1 - self.haircut / 10_000) + 1e-9
                for cash, row in zip(money, bonds, strict=True)
            ):
                return Reason.UNBACKED
        self.money, self.bonds = money, bonds
        for name in p.payment_ids:
            self.status[name] = "final"
        self.version += 2 * (len(p.payment_ids) if p.mode is Mode.ORDERED else 1)
        return None

    def close(self) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        self.closed = True
        self.version += 1
        self.status = {k: v if v == "final" else "residual" for k, v in self.status.items()}
        return None


def run_sequence(rng: random.Random, tally: Counter[str]) -> None:
    n, issues = rng.randint(2, 4), rng.randint(1, 3)
    most = rng.choice([3, 20])
    money = [rng.randint(0, most) for _ in range(n)]
    bonds = [[rng.randint(0, 12) for _ in range(issues)] for _ in range(n)]
    haircut = rng.choice([None, 0, 500, 5000, 9500])
    opening = Holdings(tuple(money), tuple(map(tuple, bonds)))
    ledger, model = SecuritiesLedger(opening, "test", CUTOFF, haircut), Model(money, bonds, haircut)
    time, close_at = 0, rng.randint(10, 30)
    for step in range(close_at + 3):
        time = CUTOFF if step >= close_at else time + rng.randint(0, 20)
        before = ledger.version, dict(ledger.state.balances), dict(ledger.state.status)
        names = [*model.terms, "ghost"]
        roll = rng.random()
        if step == close_at:
            what, receipt, expected = "close", ledger.close(), model.close()
        elif roll < 0.4:
            name = rng.choice(names) if rng.random() < 0.1 else f"t{step}"
            t = trade(name, rng.randrange(n), rng.randrange(n + (rng.random() < 0.1)),
                      rng.randint(0, 15), rng.randrange(issues), time)  # fmt: skip
            what, receipt, expected = "agree", ledger.agree(t), model.agree(t)
        elif roll < 0.65:
            new = [i for i, status in model.status.items() if status == "recognized"]
            name = rng.choice(new) if new and rng.random() < 0.9 else rng.choice(names)
            what, receipt, expected = "ready", ledger.ready(time, name), model.ready(name)
        else:
            queue = [i for i, status in model.status.items() if status == "eligible"]
            batch = rng.sample(queue, min(len(queue), rng.choice([0, 1, 1, 2, 2, 3, 4])))
            if rng.random() < 0.1:
                batch.append(rng.choice(names))
            p = Proposal(model.version - (rng.random() < 0.05),
                         "thief" if rng.random() < 0.05 else "test", tuple(batch),
                         rng.choice(list(Mode)))  # fmt: skip
            what, receipt, expected = f"commit {p.mode}", ledger.commit(time, p), model.commit(p)
        tally[f"{what}: {receipt.reason or 'accepted'}"] += 1
        assert receipt.reason == expected, (step, what)
        if not receipt.accepted:
            after = ledger.version, dict(ledger.state.balances), dict(ledger.state.status)
            assert after == before
        assert ledger.version == receipt.version == model.version
        shown = ledger.snapshot(time)
        assert (shown.money.tolist(), shown.bonds.tolist()) == (model.money, model.bonds)
        for i, cash in enumerate(model.money):
            borrowed = -balance(ledger, i, "borrowing", "central_bank")
            assert (balance(ledger, i, "money"), borrowed) == (max(0, cash), max(0, -cash))
        assert {t.trade_id for t in shown.queue} == {
            i for i, status in model.status.items() if status == "eligible"
        }
        assert ledger.state.status == model.status
        check(ledger)
    assert rebuild(loads(dumps(ledger.journal))) == ledger.state


def test_hostile_requests_keep_the_books() -> None:
    tally: Counter[str] = Counter()
    for seed in range(1500):
        run_sequence(random.Random(seed), tally)
    for mode in Mode:
        reasons = {k.split(": ")[1] for k in tally if k.startswith(f"commit {mode}")}
        assert reasons == {"accepted", *Reason} - {Reason.INVALID, Reason.OVER_LIMIT, Reason.FAILED}
        assert tally[f"commit {mode}: accepted"] > 200


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(8))
def test_ten_thousand_hostile_sequences(shard: int) -> None:
    for seed in range(10_000 + 1250 * shard, 10_000 + 1250 * (shard + 1)):
        run_sequence(random.Random(seed), Counter())


# Choosing


def shot(money: list[int], bonds: list[list[int]], *trades: Trade, haircut: int | None = None,
         fresh: int | None = None, time: int = 100) -> TradeSnapshot:  # fmt: skip
    count = len(trades) if fresh is None else fresh
    return TradeSnapshot(7, time, np.array(money), np.array(bonds), trades, count, haircut)


def test_room_is_exact() -> None:
    money, bonds = np.array([-3, 5]), np.array([[4, 6], [0, 0]])
    assert room(money, bonds, None).tolist() == [-30_000, 50_000]
    assert room(money, bonds, 350).tolist() == [-30_000 + 10 * 9_650, 50_000]
    assert (cost(None), cost(350)) == (10_000, 350)


def test_one_by_one_goes_back_to_older_trades_once_something_moves() -> None:
    """B cannot deliver to A until C has sold to B. C's trade is the newer one."""
    old, new = trade("old", A, B, 5), trade("new", B, C, 5)
    snapshot = shot([5, 5, 0], [[0], [0], [5]], old, new, fresh=1)
    proposal = OneByOne().propose(snapshot)
    assert (proposal.payment_ids, proposal.mode) == (("new", "old"), Mode.ORDERED)
    stuck = shot([5, 0, 0], [[0], [0], [5]], old, new, fresh=1)
    assert OneByOne().propose(stuck).payment_ids == ()
    # With credit, B can borrow all but the haircut, which it has.
    credit = shot([5, 1, 0], [[0], [0], [5]], old, new, fresh=1, haircut=TENTH)
    assert OneByOne().propose(credit).payment_ids == ("new", "old")


def test_the_simple_rule_by_hand() -> None:
    """A holds 6 and buys 3, 4 and 9, so it is 10 short. No one trade covers that, so the 9 goes.
    It is then 1 short, and the 3 covers it. Neither fits again.
    """
    trades = trade("a", A, B, 3), trade("b", A, B, 4), trade("c", A, B, 9)
    assert by_rule(shot([6, 0], [[0], [20]], *trades)) == [False, True, False]
    # The same with bonds: B can deliver only 6.
    assert by_rule(shot([20, 0], [[0], [6]], *trades)) == [False, True, False]
    # With credit at 50%, buying 16 uses 8 of the 6 that A holds. A trade of 4 covers that.
    credit = shot([6, 0], [[0], [20]], *trades, haircut=5000)
    assert by_rule(credit) == [True, False, True]
    # A batch that pays for itself goes in full.
    ring = trade("p", A, B, 5), trade("q", B, C, 5, bond=1), trade("r", C, A, 5)
    assert by_rule(shot([0, 0, 0], [[0, 0], [5, 0], [0, 5]], *ring)) == [True] * 3


def test_the_simple_rule_adds_back_the_largest_that_fits() -> None:
    """B is 12 short and the 13 covers it. The 4, dropped for A's money first, then fits."""
    trades = [trade("a", A, B, 13), trade("b", A, B, 4), trade("c", A, B, 5)]
    snapshot = shot([10, 0], [[0], [30]], *trades)
    assert by_rule(snapshot) == [False, True, True]


def random_queue(rng: random.Random) -> TradeSnapshot:
    n, issues = rng.randint(2, 4), rng.randint(1, 3)
    trades = []
    for k in range(rng.randint(1, 10)):
        buyer, seller = rng.sample(range(n), 2)
        at = rng.randint(0, 99)
        trades.append(trade(f"t{k}", buyer, seller, rng.randint(1, 15), rng.randrange(issues), at,
                            rng.randint(at, 100)))  # fmt: skip
    trades.sort(key=lambda t: t.agreed_at)
    return shot([rng.randint(0, 12) for _ in range(n)],
                [[rng.randint(0, 8) for _ in range(issues)] for _ in range(n)],
                *trades, haircut=rng.choice([None, 350, 2000]))  # fmt: skip


def best_by_trying_all(s: TradeSnapshot) -> tuple[int, int]:
    best = 0, 0
    for take in itertools.product((False, True), repeat=len(s.queue)):
        chosen = [t for t, x in zip(s.queue, take, strict=True) if x]
        money: list[float] = s.money.tolist()
        bonds = s.bonds.tolist()
        for t in chosen:
            money[t.buyer] -= t.amount
            money[t.seller] += t.amount
            bonds[t.buyer][t.bond] += t.amount
            bonds[t.seller][t.bond] -= t.amount
        if s.haircut is not None:
            money = [
                m + sum(row) * (1 - s.haircut / 10_000) for m, row in zip(money, bonds, strict=True)
            ]
        if min(money) >= -1e-9 and min(map(min, bonds)) >= 0:
            value = sum(t.amount for t in chosen)
            best = max(best, (value, sum(t.amount * (s.time - t.agreed_at) for t in chosen)))
    return best


def compare_with_all(seeds: range) -> tuple[int, int]:
    beaten = solved = 0
    for seed in seeds:
        s = random_queue(random.Random(seed))
        rule = by_rule(s)
        assert payable(s, rule)
        proposal = NexusTrades().propose(s)
        d = dict(proposal.diagnostics)
        ids = set(proposal.payment_ids)
        assert payable(s, [t.trade_id in ids for t in s.queue])
        value, waited = best_by_trying_all(s)
        assert (d["value"], d["waiting"]) == (d["value_bound"], d["waiting_bound"])
        assert (d["value"], d["waiting"]) == (value, waited), seed
        assert sum(t.amount for t in s.queue if t.trade_id in ids) == value
        by_rule_value = sum(t.amount for t, x in zip(s.queue, rule, strict=True) if x)
        assert by_rule_value <= value
        beaten += by_rule_value < value
        solved += d["source"] == "solver"
    return beaten, solved


def test_nexus_matches_the_best_of_every_batch() -> None:
    beaten, solved = compare_with_all(range(150))
    assert 10 < beaten <= solved


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(4))
def test_nexus_matches_the_best_on_a_thousand_queues(shard: int) -> None:
    compare_with_all(range(1000 + 250 * shard, 1000 + 250 * (shard + 1)))


def test_nexus_falls_back_to_the_rule_without_work() -> None:
    for seed in range(60):
        s = random_queue(random.Random(seed))
        proposal, rule = NexusTrades(0).propose(s), Together().propose(s)
        assert proposal.payment_ids == rule.payment_ids
        d = dict(proposal.diagnostics)
        if len(rule.payment_ids) < len(s.queue):
            assert d["source"] == "rule"
            assert int(d["value_bound"]) > int(d["value"])


def test_a_bond_that_backs_a_loan_can_always_be_sold() -> None:
    """So nobody has to choose between keeping bonds for loans and selling them."""
    rng = random.Random(4)
    for _ in range(500):
        haircut = rng.choice([0, 350, 5000])
        bonds = [rng.randint(0, 9) for _ in range(3)]
        most = sum(bonds) * (10_000 - haircut) // 10_000
        money, j = -rng.randint(0, most), rng.randrange(3)
        if not bonds[j]:
            continue
        sale = trade("t", B, A, rng.randint(1, bonds[j]), bond=j)
        s = shot([money, 100], [bonds, [0, 0, 0]], sale, haircut=haircut)
        assert OneByOne().propose(s).payment_ids == ("t",)
        assert by_rule(s) == [True]


# Whole days against a separate, simpler program


def random_day(rng: random.Random) -> tuple[Holdings, list[Trade]]:
    n, issues = rng.randint(2, 5), rng.randint(1, 3)
    trades = []
    for k in range(rng.randint(1, 25)):
        buyer, seller = rng.sample(range(n), 2)
        at = 10 * rng.randint(0, 80)
        wait = rng.choice([0, 0, 0, 150, 400])
        trades.append(trade(f"t{k:02d}", buyer, seller, rng.randint(1, 12), rng.randrange(issues),
                            at, at + wait))  # fmt: skip
    trades.sort(key=lambda t: (t.agreed_at, t.trade_id))
    money, most = tuple(rng.randint(0, 12) for _ in range(n)), rng.choice([6, 30])
    return Holdings(money, tuple(tuple(rng.randint(0, most) for _ in range(issues))
                                 for _ in range(n))), trades  # fmt: skip


def reference(
    opening: Holdings, trades: list[Trade], every: int, haircut: int | None
) -> tuple[dict[str, int], list[int], list[list[int]]]:
    """Plain lists. With `every`, takes the best batch by the policy's own rule, from scratch."""
    money, bonds = list(opening.money), [list(row) for row in opening.bonds]
    done: dict[str, int] = {}

    def shift(t: Trade, sign: int) -> None:
        money[t.buyer] -= sign * t.amount
        money[t.seller] += sign * t.amount
        bonds[t.buyer][t.bond] += sign * t.amount
        bonds[t.seller][t.bond] -= sign * t.amount

    def spare(i: int) -> float:
        return money[i] + (0 if haircut is None else sum(bonds[i]) * (1 - haircut / 10_000))

    def fine() -> bool:
        return min(map(min, bonds)) >= 0 and min(map(spare, range(len(money)))) >= -1e-9

    times = sorted({t.ready_at for t in trades}) if not every else range(0, CUTOFF + 1, every)
    for time in times:
        if time > CUTOFF:
            break
        queue = [t for t in trades if t.ready_at <= time and t.trade_id not in done]
        queue.sort(key=lambda t: (t.ready_at, t.trade_id))
        if not every:
            going = True
            while going:
                going = False
                for t in queue:
                    if t.trade_id in done:
                        continue
                    shift(t, 1)
                    if fine():
                        done[t.trade_id], going = time, True
                    else:
                        shift(t, -1)
            continue
        kept = list(queue)
        for t in kept:
            shift(t, 1)
        while not fine():
            people = range(len(money))
            cash = min((spare(i), i) for i in people)
            bond = min((bonds[i][j], i, j) for i in people for j in range(len(bonds[0])))
            if bond[0] <= cash[0] + 1e-9:
                blamed = [t for t in kept if (t.seller, t.bond) == bond[1:]]
                need, unit = float(-bond[0]), 1.0
            else:
                blamed = [t for t in kept if t.buyer == cash[1]]
                need, unit = -cash[0], 1.0 if haircut is None else haircut / 10_000
            enough = [t for t in blamed if t.amount * unit >= need - 1e-9]
            out = (
                min(enough, key=lambda t: (t.amount, -queue.index(t)))
                if enough
                else max(blamed, key=lambda t: (t.amount, queue.index(t)))
            )
            kept.remove(out)
            shift(out, -1)
        while True:
            for t in sorted(queue, key=lambda t: (-t.amount, queue.index(t))):
                if t not in kept:
                    shift(t, 1)
                    if fine():
                        kept.append(t)
                        break
                    shift(t, -1)
            else:
                break
        for t in kept:
            done[t.trade_id] = time
    return done, money, bonds


@pytest.mark.parametrize("every", [0, 100])
def test_random_days_match_a_separate_program(every: int) -> None:
    rng, unsettled, lent = random.Random(31 + every), 0, 0
    for _ in range(300):
        opening, trades = random_day(rng)
        haircut = rng.choice([None, 350, 2000, 9000])
        policy: TradePolicy = Together() if every else OneByOne()
        times = range(0, CUTOFF + 1, every) if every else None
        run = run_trades(opening, trades, times, CUTOFF, policy, haircut=haircut)
        done, money, bonds = reference(opening, trades, every, haircut)
        journal = run.ledger.journal
        assert {k: a for k, (a, _) in settled_at(journal).items()} == done
        last = run.ledger.snapshot(CUTOFF)
        assert (last.money.tolist(), last.bonds.tolist()) == (money, bonds)
        found = lending(journal, CUTOFF)
        assert found["unpaid"] == sum(max(0, -x) for x in money)
        unsettled += len(trades) > len(done)
        lent += found["peak"] > 0
        assert rebuild(loads(dumps(journal))).balances == run.ledger.state.balances
    assert unsettled > 100
    assert lent > 50


# What a day looked like


def small_day(opening: Holdings, *trades: Trade, dealers: int = 2) -> TradeDay:
    return TradeDay(opening, trades, CUTOFF, dealers)


def test_the_outcome_by_hand() -> None:
    """Of trades worth 10 and 30, agreed at 0 and 500, one settles after 200 and one never. In a
    third, worth 20, the bonds move at 100 and the money at 400."""
    trades = trade("a", A, B, 10), trade("b", B, C, 30, at=500), trade("c", C, A, 20)
    day = small_day(Holdings((0, 0, 0), ((0,), (0,), (0,))), *trades)
    found = outcome(day, {"a": (200, 200), "c": (100, 400)})
    assert (found.trades, found.value, found.settled, found.settled_value) == (3, 60, 2, 30)
    assert found.waited == 10 * 200 + 30 * 500 + 20 * 400
    assert found.possible == 10 * 1000 + 30 * 500 + 20 * 1000
    assert found.delay == pytest.approx(25_000 / 45_000)
    assert found.dealer_tail == pytest.approx((2000 + 15_000) / (10_000 + 15_000))  # B's
    assert found.unmatched == 20 * 300
    half = outcome(day, {"a": (200, None)})
    assert (half.settled, half.unmatched) == (0, 10 * 800)
    slow = small_day(day.opening, trade("a", A, B, 10, ready=300))
    assert outcome(slow, {"a": (400, 400)}).delay == pytest.approx(0.4)  # from its agreement
    late = run_trades(
        day.opening, [trade("a", A, B, 1, ready=CUTOFF + 1)], None, CUTOFF, OneByOne()
    )
    assert settled_at(late.ledger.journal) == {}


def test_bonds_and_money_apart_by_hand() -> None:
    """B has no bonds until C delivers at 300, but A pays B at once. B then pays C from that."""
    trades = trade("a", A, B, 5), trade("b", B, C, 5, at=300)
    day = small_day(Holdings((5, 0, 0), ((0,), (0,), (5,))), *trades)
    assert apart(day) == {"a": (300, 0), "b": (300, 300)}
    bare = small_day(Holdings((5, 0, 0), ((0,), (0,), (0,))), *trades)
    assert apart(bare) == {"a": (None, 0), "b": (None, 300)}


# The simulated market


def test_the_days_match_the_published_figures() -> None:
    m = plan()["market"]
    drawn = [draw_trades(1, 16_000 + k, 1_000_000) for k in range(40)]
    dealers = m["dealers"]
    rows = np.vstack(drawn)
    between = (rows[:, 1] < dealers) & (rows[:, 2] < dealers)
    assert rows[~between, 4].sum() / 40 == pytest.approx(m["customer_value"], rel=0.05)
    assert rows[between, 4].sum() / 40 == pytest.approx(m["dealer_value"], rel=0.05)
    first = dealers
    for mean, clients in zip(m["mean_trade"], m["clients"], strict=True):
        who = np.maximum(rows[:, 1], rows[:, 2])
        mine = rows[(who >= first) & (who < first + clients) & ~between]
        assert mine[:, 4].mean() == pytest.approx(mean, rel=0.08)
        first += clients
    assert first == dealers + 168 == rows[:, 1:3].max() + 1
    clients_buy = rows[~between][:, 1] >= dealers
    assert clients_buy.mean() == pytest.approx(0.5, abs=0.02)
    band = np.bincount(rows[:, 3] // m["bonds_per_band"], weights=rows[:, 4])
    assert 100 * band / band.sum() == pytest.approx(np.array(m["bands"]), abs=1.5)
    assert 1e4 * (dealer_shares() ** 2).sum() == pytest.approx(739, rel=0.03)
    assert bond_shares().sum() == pytest.approx(1)
    assert (rows[:, 4].min() >= 1) and (rows[:, 4].max() <= m["largest"])
    assert rows[:, 0].max() < m["last_trade"]
    assert (rows[:, 1] != rows[:, 2]).all()


def test_sizes_have_the_mean_asked_for() -> None:
    rng = np.random.default_rng(3)
    for mean, cap in ((2_540, 1_000_000), (16_450, 1_000_000), (16_450, 100_000)):
        assert sizes(rng, mean, 400_000, cap).mean() == pytest.approx(mean, rel=0.02)


def test_covering_brings_every_dealer_back_to_nothing() -> None:
    m = plan()["market"]
    rows = draw_trades(1, 16_000, 1_000_000)
    for every in (3600, 7200):
        covers = covering(rows, every, np.random.default_rng(0))
        assert covers[:, 4].max() <= m["cover_piece"]
        dealer = np.minimum(covers[:, 1], covers[:, 2])
        assert (dealer < m["dealers"]).all()
        assert (np.maximum(covers[:, 1], covers[:, 2]) >= m["dealers"]).all()
        for end in range(every, m["last_trade"] + 1, every):
            position: defaultdict[tuple[int, int], int] = defaultdict(int)
            for part, limit in ((rows, end - 1), (covers, end)):
                for time, buyer, seller, bond, amount in part.tolist():
                    if time <= limit:
                        position[buyer, bond] += amount
                        position[seller, bond] -= amount
            left = {k: v for k, v in position.items() if k[0] < m["dealers"] and v}
            assert not left


def test_days_differ_only_as_asked() -> None:
    s = plan()["settings"]
    base = make(1, 16_000, 3600, 1.0, False, 1_000_000)
    m, usual = plan()["market"], 36_100_000
    shares = dealer_shares()
    for i in (0, 18):
        assert base.opening.money[i] == round(0.1 * usual * shares[i])
        assert base.opening.bonds[i][8] == round(0.2 * usual * shares[i] * bond_shares()[8])
    rich = make(1, 16_000, 3600, 3.0, False, 1_000_000)
    assert rich.trades == base.trades
    assert sum(rich.opening.money[:19]) == pytest.approx(3 * sum(base.opening.money[:19]), rel=1e-6)
    for i in (0, 18):
        assert sum(rich.opening.bonds[i]) == pytest.approx(3 * sum(base.opening.bonds[i]), rel=1e-3)
    assert rich.opening.money[19:] == base.opening.money[19:]
    late = make(1, 16_000, 3600, 1.0, True, 1_000_000)
    moved = [t for t in late.trades if t.ready_at != t.agreed_at]
    assert all(t.ready_at == t.agreed_at + 7200 and t.seller >= m["dealers"] for t in moved)
    sold = sum(t.amount for t in late.trades if t.seller >= m["dealers"])
    assert 0.02 <= sum(t.amount for t in moved) / sold < 0.05
    never = make(1, 16_000, 0, 1.0, False, 1_000_000)
    assert len(never.trades) == len(draw_trades(1, 16_000, 1_000_000)) < len(base.trades)
    assert make(1, 16_001, 3600, 1.0, False, 1_000_000).trades != base.trades
    assert s["haircut"] == 350
    # Clients can always pay and deliver.
    spent = np.zeros(19 + 168, dtype=np.int64)
    for t in base.trades:
        spent[t.buyer] += t.amount
    assert (np.array(base.opening.money)[19:] >= spent[19:]).all()


# What the study runs


def test_a_cell_checks_what_it_is_given() -> None:
    with pytest.raises(ValueError, match="batches"):
        run_cell(Cell(1, 16_000, ONE, 120))
    with pytest.raises(ValueError, match="batches"):
        run_cell(Cell(1, 16_000, SIMPLE))
    for wrong in (Cell(1, 16_000, APART, 120), Cell(1, 16_000, APART, credit=True)):
        with pytest.raises(ValueError, match="apart"):
            run_cell(wrong)


def test_keys_tell_every_cell_apart() -> None:
    base = Cell(1, 2, SIMPLE, 120)
    others = [Cell(2, 2, SIMPLE, 120), Cell(1, 3, SIMPLE, 120), Cell(1, 2, SOLVER, 120),
              Cell(1, 2, SIMPLE, 600), Cell(1, 2, SIMPLE, 120, True),
              Cell(1, 2, SIMPLE, 120, scarce=3.0), Cell(1, 2, SIMPLE, 120, cover=0),
              Cell(1, 2, SIMPLE, 120, late=True), Cell(1, 2, SIMPLE, 120, known=True),
              Cell(1, 2, SIMPLE, 120, largest=2)]  # fmt: skip
    assert len({c.key for c in [base, *others]}) == 11


def test_a_real_day_in_several_ways() -> None:
    one = run_cell(Cell(1, 16_000, ONE))
    credit = run_cell(Cell(1, 16_000, ONE, credit=True))
    batch = run_cell(Cell(1, 16_000, SIMPLE, 600))
    solver = run_cell(Cell(1, 16_000, SOLVER, 600))
    known = run_cell(Cell(1, 16_000, SIMPLE, 600, known=True))
    assert one["delay"] > 2 * max(credit["delay"], batch["delay"])
    assert credit["peak"] > one["peak"] == 0
    assert solver["proven"] == solver["decisions"] == 61
    assert solver["delay"] == pytest.approx(batch["delay"], rel=0.02)
    assert known["waited"] == 0 and known["settled"] == known["trades"]
    assert {r["value"] for r in (one, credit, batch, solver, known)} == {one["value"]}


def test_batches_not_proven_best_are_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    class Hurried(NexusTrades):
        def __init__(self) -> None:
            super().__init__(0)

    monkeypatch.setitem(securities.POLICIES, SOLVER, Hurried)
    found = run_cell(Cell(1, 16_000, SOLVER, 600, scarce=0.333333))
    assert 0 < found["fallbacks"] == found["decisions"] - found["proven"]


def test_the_ways_are_those_in_the_plan() -> None:
    main, compared = securities_study.main_ways(), securities_study.compared_ways()
    assert len(main) == len(set(main)) == 11
    assert set(compared) < set(main)
    assert compared == [
        (ONE, 0, False), (ONE, 0, True), (SIMPLE, 120, False), (SIMPLE, 120, True),
        (SIMPLE, 600, False), (SOLVER, 600, False),
    ]  # fmt: skip
    where = securities_study.variations()
    assert [w[0] for w in where] == [0.333333, 3.0, 1.0, 1.0, 1.0, 1.0, 1.0]
    assert [w[1] for w in where] == [3600, 3600, 7200, 0, 3600, 3600, 3600]
    assert [w[2:] for w in where[4:]] == [
        (True, False, 1_000_000), (False, True, 1_000_000), (False, False, 5_000_000)
    ]  # fmt: skip


def test_verdicts() -> None:
    def i(low: float, high: float) -> Interval:
        return Interval((low + high) / 2, low, high)

    fine, bad, m = i(-0.02, 0.01), i(0.01, 0.03), securities_study
    assert m.verdict(i(0.06, 0.2), fine, "yes", "no") == "yes"
    assert "guardrail failed" in m.verdict(i(0.06, 0.2), bad, "yes", "no")
    assert m.verdict(i(-0.04, 0.04), fine, "yes", "no") == "no"
    assert m.verdict(i(0.04, 0.06), fine, "yes", "no") == "Inconclusive"
    assert m.verdict(i(-0.06, 0.01), fine, "yes", "no") == "Inconclusive"
    assert m.cleverness(i(0.06, 0.1)) == "contradicted"
    assert m.cleverness(i(0.0, 0.04)) == "not contradicted"
    assert m.cleverness(i(0.0, 0.06)) == "left open"


def test_the_whole_study_on_two_days(tmp_path: Path) -> None:
    with securities_lab(tmp_path / "lab", 4) as lab:
        tables = securities_study.run(lab, 1, 16_000, 2, 2)
    assert [len(t) for t in tables] == [2 * 11, 2 * 7 * 6]
    reaction_retest.save_tables(tmp_path / "out", tables, "x", {"plan": plan()})
    text = securities_study.write(tmp_path / "out").read_text()
    assert "nan" not in text
    rows = runner.read_rows(tmp_path / "out" / "days.csv")
    varied = runner.read_rows(tmp_path / "out" / "checks.csv")

    # The tests and some of the tables, worked out again from the saved rows.
    def total(name: str, policy: str, every: int, credit: bool, **where: str) -> float:
        source = varied if where else rows
        return sum(
            float(r[name])
            for r in source
            if (r["policy"], r["every"], r["credit"]) == (policy, str(every), str(credit))
            and all(r[k] == v for k, v in where.items())
        )

    def d(*how: object, **where: str) -> float:
        return total("delay", *how, **where)  # type: ignore[arg-type]

    lines = text.splitlines()
    wanted = [1 - d(SIMPLE, 120, False) / d(ONE, 0, False),
              1 - d(SIMPLE, 120, True) / d(ONE, 0, True),
              1 - d(SOLVER, 600, False) / d(SIMPLE, 600, False)]  # fmt: skip
    tests = [x.split(" | ")[1] for x in lines if x.startswith(("| 1. ", "| 2. ", "| 3. "))]
    assert [t.split("%")[0] for t in tests] == [f"{100 * w:+.1f}" for w in wanted]
    gone = d(ONE, 0, False) - d(SIMPLE, 120, True)
    alone = [(d(ONE, 0, False) - d(*x)) / gone for x in ((SIMPLE, 120, False), (ONE, 0, True))]
    sentence = next(x for x in lines if x.startswith("Of the delay"))
    assert f"together alone removes {100 * alone[0]:+.1f}%" in sentence
    assert f"credit alone {100 * alone[1]:+.1f}%" in sentence
    poor = next(x for x in lines if x.startswith("| Dealers' own money and bonds x 0.33 |"))
    want = 1 - d(SIMPLE, 120, False, scarce="0.333333") / d(ONE, 0, False, scarce="0.333333")
    assert poor.split(" | ")[2].split("%")[0] == f"{100 * want:+.1f}"
    loose = next(x for x in lines if x.startswith("| Bonds and money moving apart"))
    exposed = total("unmatched", APART, 0, False) / total("value", APART, 0, False) / 60
    assert loose.strip("| ").split(" | ")[-1] == f"{exposed:.1f}"
    credit = next(x for x in lines if x.startswith("| One by one, with credit |"))
    assert f"£{total('peak', ONE, 0, True) / 2 / 1e6:.2f}bn" in credit
    for name in ("Never covered", "every 2 hours", "deliver late", "known from the opening",
                 "Almost nothing waits", "Trades of up to £5bn"):  # fmt: skip
        assert name in text
    with pytest.raises(ValueError, match="twice"):
        securities_study.by_arm([*rows, rows[0]])
    with pytest.raises(ValueError, match="same days"):
        securities_study.by_arm(rows[:-1])


def test_a_refused_batch_stops_the_day() -> None:
    class Greedy:
        policy_id = "greedy"

        def propose(self, snapshot: TradeSnapshot) -> Proposal:
            ids = tuple(t.trade_id for t in snapshot.queue)
            return Proposal(snapshot.version, self.policy_id, ids, Mode.SIMULTANEOUS)

    def go(money: int) -> TradeRun:
        opening = Holdings((money, 0), ((0,), (5,)))
        return run_trades(opening, [trade("t", A, B, 5)], None, CUTOFF, Greedy())

    assert settled_at(go(5).ledger.journal) == {"t": (0, 0)}
    with pytest.raises(RuntimeError, match="unfunded"):
        go(4)
