"""A ledger for bond trades. Bonds and money change hands in one record, or not at all.

It works like `gaia.ledger`: every request returns a `Receipt`, a rejected one changes nothing, and
the state is the journal applied in order. Participants hold money at the central bank and bonds at
a depository. With automatic credit, the central bank lends whatever a participant is short of
when a trade settles, backed by its bonds, and is repaid from the first money that comes in.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from contract import Mode, Proposal, Reason, Receipt
from contract.trades import WHOLE, Trade, TradePolicy, TradeSnapshot
from gaia.journal import CENTRAL_BANK, Account, Kind, Line, Record, State, Status


@dataclass(frozen=True, slots=True)
class Holdings:
    """What each participant starts with, in minor units: money, and bonds by issue."""

    money: tuple[int, ...]
    bonds: tuple[tuple[int, ...], ...]

    def __post_init__(self) -> None:
        if len(self.money) != len(self.bonds) or len(self.money) < 2:
            raise ValueError("need money and bonds for at least two participants")
        if len({len(row) for row in self.bonds}) != 1 or not self.bonds[0]:
            raise ValueError("every participant needs an amount of every bond")
        if any(type(x) is not int or x < 0 for row in (self.money, *self.bonds) for x in row):
            raise ValueError("holdings must be non-negative integers")


def participant(i: int) -> str:
    return f"participant:{i}"


def depository(bond: int) -> str:
    """The part of the depository that holds one bond issue."""
    return f"depository:{bond}"


class SecuritiesLedger:
    def __init__(
        self, opening: Holdings, policy_id: str, cutoff: int, haircut: int | None = None
    ) -> None:
        """`haircut`, in basis points, switches on automatic credit."""
        if haircut is not None and not 0 <= haircut < WHOLE:
            raise ValueError("a haircut must be below 100%")
        self.opening, self.policy_id, self.cutoff = opening, policy_id, cutoff
        self.haircut = haircut
        self.trades: dict[str, Trade] = {}
        self.state = State()
        self._journal: list[Record] = []
        # The same balances as the journal's, kept as arrays because policies read them often.
        self._money = np.array(opening.money, dtype=np.int64)  # less anything borrowed
        self._bonds = np.array(opening.bonds, dtype=np.int64)
        self._queue: dict[str, Trade] = {}
        self._fresh = 0
        self._append(0, Kind.OPENING, _opening_lines(opening))

    @property
    def version(self) -> int:
        return len(self._journal)

    @property
    def journal(self) -> tuple[Record, ...]:
        return tuple(self._journal)

    def agree(self, trade: Trade) -> Receipt:
        """Record what each side now owes the other."""
        t = trade
        if self._closed_at(t.agreed_at):
            return self._reject(Reason.CLOSED)
        if not self._valid(t):
            return self._reject(Reason.INVALID)
        if t.trade_id in self.trades:
            return self._reject(Reason.DUPLICATE)
        self._append(t.agreed_at, Kind.TRADE, _agreed_lines(t), ((t.trade_id, Status.RECOGNIZED),))
        self.trades[t.trade_id] = t
        return Receipt(self.version)

    def ready(self, time: int, trade_id: str) -> Receipt:
        """The trade may now settle, and joins the queue."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        if trade_id not in self.trades:
            return self._reject(Reason.UNKNOWN)
        if self.state.status[trade_id] is not Status.RECOGNIZED:
            return self._reject(Reason.DUPLICATE)
        self._append(time, Kind.RELEASE, (), ((trade_id, Status.ELIGIBLE),))
        self._queue[trade_id] = self.trades[trade_id]
        self._fresh += 1
        return Receipt(self.version)

    def snapshot(self, time: int) -> TradeSnapshot:
        self._require_not_past(time)
        money, bonds = self._money.copy(), self._bonds.copy()
        money.flags.writeable = bonds.flags.writeable = False
        queue, fresh = tuple(self._queue.values()), self._fresh
        return TradeSnapshot(self.version, time, money, bonds, queue, fresh, self.haircut)

    def seen(self) -> None:
        """A policy has looked at the queue, so nothing in it is new any more."""
        self._fresh = 0

    def commit(self, time: int, proposal: Proposal) -> Receipt:
        """Recheck a proposal from scratch, then settle all of it or none of it."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        if proposal.snapshot_version != self.version:
            return self._reject(Reason.STALE)
        if proposal.policy_id != self.policy_id:
            return self._reject(Reason.UNAUTHORIZED)
        if not isinstance(proposal.mode, Mode):
            return self._reject(Reason.INVALID)
        ids = proposal.payment_ids
        if not ids:
            return self._reject(Reason.EMPTY)
        if len(set(ids)) != len(ids):
            return self._reject(Reason.DUPLICATE)
        if any(i not in self.trades for i in ids):
            return self._reject(Reason.UNKNOWN)
        if any(i not in self._queue for i in ids):
            return self._reject(Reason.WRONG_STATUS)
        batch = [self.trades[i] for i in ids]
        steps = [[t] for t in batch] if proposal.mode is Mode.ORDERED else [batch]
        refused = self._short(steps)
        if refused:
            return self._reject(refused)
        for step in steps:
            self._settle(time, step)
        return Receipt(self.version)

    def close(self) -> Receipt:
        """Cutoff. Unsettled trades stay on the books, and loans as loans."""
        if self.state.closed:
            return self._reject(Reason.CLOSED)
        unsettled = tuple(
            (i, Status.RESIDUAL)
            for i, status in self.state.status.items()
            if status in (Status.RECOGNIZED, Status.ELIGIBLE)
        )
        self._append(self.cutoff, Kind.CUTOFF, (), unsettled)
        self._queue.clear()
        return Receipt(self.version)

    def _short(self, steps: Sequence[Sequence[Trade]]) -> Reason | None:
        """Why these steps cannot be taken in turn, if they cannot. Touches only what they move."""
        money: dict[int, int] = {}
        held: dict[int, int] = {}  # all bonds of a participant
        bonds: dict[tuple[int, int], int] = {}
        for step in steps:
            for t in step:
                for who, sign in ((t.buyer, 1), (t.seller, -1)):
                    if who not in money:
                        money[who] = int(self._money[who])
                        held[who] = int(self._bonds[who].sum())
                    key = who, t.bond
                    if key not in bonds:
                        bonds[key] = int(self._bonds[key])
                    money[who] -= sign * t.amount
                    held[who] += sign * t.amount
                    bonds[key] += sign * t.amount
            touched = {who for t in step for who in (t.buyer, t.seller)}
            if any(bonds[t.seller, t.bond] < 0 for t in step):
                return Reason.UNFUNDED
            for who in touched:
                if self.haircut is None:
                    if money[who] < 0:
                        return Reason.UNFUNDED
                elif money[who] * WHOLE + held[who] * (WHOLE - self.haircut) < 0:
                    return Reason.UNBACKED
        return None

    def _settle(self, time: int, step: Sequence[Trade]) -> None:
        lines = [line for t in step for line in _settlement_lines(t)]
        change: defaultdict[int, int] = defaultdict(int)
        for t in step:
            change[t.buyer] -= t.amount
            change[t.seller] += t.amount
        for who, amount in change.items():
            before = int(self._money[who])
            borrowed = max(0, -(before + amount)) - max(0, -before)
            if borrowed:
                lines += _loan_lines(who, borrowed)
        done = tuple((t.trade_id, Status.SETTLED) for t in step)
        self._append(time, Kind.SETTLEMENT, tuple(lines), done)
        self._append(time, Kind.FINALITY, (), tuple((i, Status.FINAL) for i, _ in done))
        for who, amount in change.items():
            self._money[who] += amount
        for t in step:
            self._bonds[t.buyer, t.bond] += t.amount
            self._bonds[t.seller, t.bond] -= t.amount
            del self._queue[t.trade_id]

    def _append(
        self,
        time: int,
        kind: Kind,
        lines: tuple[Line, ...],
        transitions: tuple[tuple[str, Status], ...] = (),
    ) -> None:
        record = Record(self.version, time, kind, lines, transitions)
        self.state.apply(record)
        self._journal.append(record)

    def _reject(self, reason: Reason) -> Receipt:
        return Receipt(self.version, reason)

    def _require_not_past(self, time: int) -> None:
        if time < self.state.time:
            raise ValueError(f"time {time} is before the last event at {self.state.time}")

    def _closed_at(self, time: int) -> bool:
        self._require_not_past(time)
        return self.state.closed or time > self.cutoff

    def _valid(self, t: Trade) -> bool:
        people, bonds = range(len(self.opening.money)), range(len(self.opening.bonds[0]))
        return (
            bool(t.trade_id)
            and type(t.amount) is int
            and t.amount > 0
            and t.buyer in people
            and t.seller in people
            and t.buyer != t.seller
            and t.bond in bonds
            and t.agreed_at <= t.ready_at
        )


# The accounts


def _bond(j: int) -> str:
    return f"bond:{j}"


def _opening_lines(opening: Holdings) -> tuple[Line, ...]:
    lines = [Line(Account(CENTRAL_BANK, "securities"), sum(opening.money))]
    for j in range(len(opening.bonds[0])):
        lines.append(Line(Account(depository(j), "global_note"), sum(b[j] for b in opening.bonds)))
    for i, (money, bonds) in enumerate(zip(opening.money, opening.bonds, strict=True)):
        p = participant(i)
        lines += [
            Line(Account(CENTRAL_BANK, "reserve_accounts", p), -money),
            Line(Account(p, "money"), money),
            Line(Account(p, "equity"), -money - sum(bonds)),
        ]
        for j, amount in enumerate(bonds):
            if amount:
                lines += [
                    Line(Account(p, "bonds", _bond(j)), amount),
                    Line(Account(depository(j), "held_for", p), -amount),
                ]
    return tuple(lines)


def _agreed_lines(t: Trade) -> tuple[Line, ...]:
    buyer, seller = participant(t.buyer), participant(t.seller)
    return (
        Line(Account(buyer, "bonds_due_in", seller), t.amount),
        Line(Account(buyer, "money_owed", seller), -t.amount),
        Line(Account(seller, "money_due_in", buyer), t.amount),
        Line(Account(seller, "bonds_owed", buyer), -t.amount),
    )


def _settlement_lines(t: Trade) -> tuple[Line, ...]:
    buyer, seller, note = participant(t.buyer), participant(t.seller), _bond(t.bond)
    return (
        *(Line(account, -amount) for account, amount in _agreed_lines(t)),
        Line(Account(buyer, "bonds", note), t.amount),
        Line(Account(buyer, "money"), -t.amount),
        Line(Account(seller, "money"), t.amount),
        Line(Account(seller, "bonds", note), -t.amount),
        Line(Account(CENTRAL_BANK, "reserve_accounts", buyer), t.amount),
        Line(Account(CENTRAL_BANK, "reserve_accounts", seller), -t.amount),
        Line(Account(depository(t.bond), "held_for", buyer), -t.amount),
        Line(Account(depository(t.bond), "held_for", seller), t.amount),
    )


def _loan_lines(who: int, amount: int) -> tuple[Line, ...]:
    """A loan if `amount` is positive and a repayment if it is negative."""
    p = participant(who)
    return (
        Line(Account(CENTRAL_BANK, "loans", p), amount),
        Line(Account(CENTRAL_BANK, "reserve_accounts", p), -amount),
        Line(Account(p, "money"), amount),
        Line(Account(p, "borrowing", CENTRAL_BANK), -amount),
    )


# An independent check of the accumulated books


ASSETS = frozenset(
    ("securities", "global_note", "money", "bonds", "bonds_due_in", "money_due_in", "loans")
)
MIRRORS = {  # (holder's account, the other side's account)
    "bonds_due_in": "bonds_owed",
    "money_due_in": "money_owed",
    "loans": "borrowing",
}


class SecuritiesAuditError(Exception):
    pass


def audit(state: State, opening: Holdings, trades: dict[str, Trade], haircut: int | None) -> None:
    """Raise `SecuritiesAuditError` naming the first broken invariant."""

    def require(ok: bool, what: str) -> None:
        if not ok:
            raise SecuritiesAuditError(what)

    get = state.balances.get
    totals: defaultdict[str, int] = defaultdict(int)
    mirrored = 0
    for account, amount in state.balances.items():
        totals[account.entity] += amount
        if amount:
            require((amount > 0) == (account.name in ASSETS), f"{account} on the wrong side")
        if account.name in MIRRORS:
            other = Account(account.counterparty, MIRRORS[account.name], account.entity)
            require(get(other, 0) == -amount, f"{account} does not match the other side")
            mirrored += amount
        elif account.name in MIRRORS.values():
            mirrored += amount
    require(not mirrored, "a debt has no matching claim")
    for entity, total in totals.items():
        require(not total, f"{entity} is out of balance by {total}")

    lent = 0
    for i, bonds in enumerate(opening.bonds):
        p = participant(i)
        money = get(Account(p, "money"), 0)
        require(money == -get(Account(CENTRAL_BANK, "reserve_accounts", p), 0), f"{p} money")
        held = 0
        for j in range(len(bonds)):
            amount = get(Account(p, "bonds", _bond(j)), 0)
            require(amount == -get(Account(depository(j), "held_for", p), 0), f"{p} bond {j}")
            held += amount
        owed = -get(Account(p, "borrowing", CENTRAL_BANK), 0)
        require(not (owed and money), f"{p} borrows money that it does not need")
        backing = 0 if haircut is None else held * (WHOLE - haircut)
        require(owed * WHOLE <= backing, f"{p} owes {owed} without enough bonds")
        lent += owed
    total_money = -sum(v for a, v in state.balances.items() if a.name == "reserve_accounts")
    require(total_money == sum(opening.money) + lent, "money appeared or vanished")
    for j in range(len(opening.bonds[0])):
        issued = get(Account(depository(j), "global_note"), 0)
        require(issued == sum(b[j] for b in opening.bonds), f"bond {j} appeared or vanished")

    unsettled: defaultdict[tuple[str, str], int] = defaultdict(int)
    for trade_id, status in state.status.items():
        if status not in (Status.SETTLED, Status.FINAL):
            t = trades[trade_id]
            unsettled[participant(t.buyer), participant(t.seller)] += t.amount
    booked = {
        (a.entity, a.counterparty): v
        for a, v in state.balances.items()
        if a.name == "bonds_due_in" and v
    }
    require(booked == dict(unsettled), "the books do not show the trades left unsettled")


# Running a day


@dataclass(frozen=True, slots=True)
class TradeRun:
    ledger: SecuritiesLedger
    proposals: tuple[Proposal, ...]


def run_trades(
    opening: Holdings,
    trades: Sequence[Trade],
    decision_times: Sequence[int] | None,
    cutoff: int,
    policy: TradePolicy,
    *,
    haircut: int | None = None,
    audit_every_step: bool = True,
) -> TradeRun:
    """At any instant trades are agreed, then become ready, then the policy decides.

    Without `decision_times`, the policy decides whenever trades have become ready. A trade that is
    not ready by the cutoff never settles. The books are always audited once at the end.
    """
    ledger = SecuritiesLedger(opening, policy.policy_id, cutoff, haircut)
    ready = [t for t in trades if t.ready_at <= cutoff]
    times = {t.ready_at for t in ready} if decision_times is None else set(decision_times)
    events = [(t.agreed_at, 0, t.trade_id) for t in trades]
    events += [(t.ready_at, 1, t.trade_id) for t in ready]
    events += [(time, 2, "") for time in times]
    by_id = {t.trade_id: t for t in trades}
    proposals = []
    for time, step, trade_id in sorted(events):
        if step == 0:
            receipt = ledger.agree(by_id[trade_id])
        elif step == 1:
            receipt = ledger.ready(time, trade_id)
        else:
            proposal = policy.propose(ledger.snapshot(time))
            ledger.seen()
            proposals.append(proposal)
            if not proposal.payment_ids:
                continue
            receipt = ledger.commit(time, proposal)
        if receipt.reason is not None:
            raise RuntimeError(f"the ledger refused {trade_id or 'a batch'}: {receipt.reason}")
        if audit_every_step:
            audit(ledger.state, opening, ledger.trades, haircut)
    ledger.close()
    audit(ledger.state, opening, ledger.trades, haircut)
    return TradeRun(ledger, tuple(proposals))
