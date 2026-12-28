"""The only component that can change a balance.

Every request returns a `Receipt`. A rejected request appends nothing, so state and version are
unchanged. The version is the number of journal records, which is why a proposal built on an
older snapshot, including a replayed one, is always stale.
"""

from collections import defaultdict
from dataclasses import dataclass

from contract import (
    Mode,
    Obligation,
    Proposal,
    QueuedPayment,
    Reason,
    Receipt,
    Snapshot,
)
from gaia.collateral import Collateral
from gaia.journal import (
    CENTRAL_BANK,
    Account,
    Kind,
    Line,
    Record,
    State,
    Status,
    bank,
    customer,
)


@dataclass(frozen=True, slots=True)
class Opening:
    """Opening positions by bank, in minor units. Loans are the balancing item."""

    reserves: tuple[int, ...]
    deposits: tuple[int, ...]
    equity: tuple[int, ...]

    def __post_init__(self) -> None:
        if not len(self.reserves) == len(self.deposits) == len(self.equity) >= 2:
            raise ValueError("need matching positions for at least two banks")
        for values in (self.reserves, self.deposits, self.equity, self.loans):
            if any(type(v) is not int or v < 0 for v in values):
                raise ValueError("opening positions must be non-negative integers")

    @property
    def loans(self) -> tuple[int, ...]:
        rows = zip(self.reserves, self.deposits, self.equity, strict=True)
        return tuple(d + e - r for r, d, e in rows)


@dataclass(frozen=True, slots=True)
class Loan:
    """`lender` is a bank, or None for the central bank."""

    lender: int | None
    amount: int


@dataclass(frozen=True, slots=True)
class Bonds:
    """Where one bank's bonds are, at market value."""

    free: int
    sent: int  # on their way to the central bank
    pledged: int
    returning: int


class Ledger:
    def __init__(
        self,
        opening: Opening,
        policy_id: str,
        cutoff: int,
        limits: tuple[int, ...] | None = None,
        collateral: Collateral | None = None,
    ) -> None:
        """`limits` is the most each bank may owe at once. Without it, nobody can borrow. With
        `collateral`, a loan from the central bank must also be backed by bonds already pledged.
        """
        self.limits = limits or (0,) * len(opening.reserves)
        if len(self.limits) != len(opening.reserves) or min(self.limits) < 0:
            raise ValueError("need one limit for each bank, none of them negative")
        self.collateral = collateral
        self._moving: list[tuple[int, int, int, bool]] = []  # due, bank, amount, to be pledged
        self.banks = len(opening.reserves)
        if collateral and len(collateral.bonds) != self.banks:
            raise ValueError("need bonds for each bank")
        self.total_reserves = sum(opening.reserves)
        self.policy_id = policy_id
        self.cutoff = cutoff
        self.state = State()
        self._journal: list[Record] = []
        self._append(0, Kind.OPENING, _opening_lines(opening) + _bond_lines(collateral))

    @property
    def version(self) -> int:
        return len(self._journal)

    @property
    def journal(self) -> tuple[Record, ...]:
        return tuple(self._journal)

    def reserves(self) -> tuple[int, ...]:
        balances = self.state.balances
        return tuple(balances[Account(bank(i), "reserves")] for i in range(self.banks))

    def debts(self, borrower: int) -> tuple[Loan, ...]:
        """What a bank has borrowed and not repaid, from the central bank first."""
        balances, b = self.state.balances, bank(borrower)
        owed = [Loan(None, -balances.get(Account(b, "central_bank_borrowing", CENTRAL_BANK), 0))]
        owed += [
            Loan(i, -balances.get(Account(b, "interbank_borrowing", bank(i)), 0))
            for i in range(self.banks)
        ]
        return tuple(loan for loan in owed if loan.amount)

    def recognize(self, obligation: Obligation) -> Receipt:
        """Record the trade: goods delivered, payment owed."""
        o = obligation
        if self._closed_at(o.recognized_at):
            return self._reject(Reason.CLOSED)
        if not self._valid(o):
            return self._reject(Reason.INVALID)
        if o.payment_id in self.state.status:
            return self._reject(Reason.DUPLICATE)
        self._append(
            o.recognized_at,
            Kind.RECOGNITION,
            _recognition_lines(o),
            ((o.payment_id, Status.RECOGNIZED),),
            o,
        )
        return Receipt(self.version)

    def release(self, time: int, payment_id: str, issued_by: int) -> Receipt:
        """Accept the paying bank's instruction. The payment joins the queue."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        status = self.state.status.get(payment_id)
        if status is None:
            return self._reject(Reason.UNKNOWN)
        obligation = self.state.obligations[payment_id]
        if issued_by != obligation.sender:
            return self._reject(Reason.UNAUTHORIZED)
        if status is not Status.RECOGNIZED:
            return self._reject(Reason.DUPLICATE)
        self._append(
            time, Kind.RELEASE, _release_lines(obligation), ((payment_id, Status.ELIGIBLE),)
        )
        return Receipt(self.version)

    def snapshot(self, time: int) -> Snapshot:
        self._require_not_past(time)
        released_at = self.state.released_at
        queue = [
            QueuedPayment(pid, o.sender, o.receiver, o.amount, released_at[pid], o.due_at)
            for pid, status in self.state.status.items()
            if status is Status.ELIGIBLE and (o := self.state.obligations[pid])
        ]
        queue.sort(key=lambda p: (p.released_at, p.payment_id))
        return Snapshot(self.version, time, self.reserves(), tuple(queue))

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
        if any(pid not in self.state.status for pid in ids):
            return self._reject(Reason.UNKNOWN)
        if any(self.state.status[pid] is not Status.ELIGIBLE for pid in ids):
            return self._reject(Reason.WRONG_STATUS)
        batch = [self.state.obligations[pid] for pid in ids]
        if not self._funded(batch, proposal.mode):
            return self._reject(Reason.UNFUNDED)
        lines = tuple(line for o in batch for line in _settlement_lines(o))
        self._append(time, Kind.SETTLEMENT, lines, tuple((pid, Status.SETTLED) for pid in ids))
        self._append(time, Kind.FINALITY, (), tuple((pid, Status.FINAL) for pid in ids))
        return Receipt(self.version)

    def pay_on_credit(
        self, time: int, payment_id: str, issued_by: int, loans: tuple[Loan, ...]
    ) -> Receipt:
        """The paying bank borrows and settles one queued payment, both or neither."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        status = self.state.status.get(payment_id)
        if status is None:
            return self._reject(Reason.UNKNOWN)
        o = self.state.obligations[payment_id]
        if issued_by != o.sender:
            return self._reject(Reason.UNAUTHORIZED)
        if status is not Status.ELIGIBLE:
            return self._reject(Reason.WRONG_STATUS)
        if not loans:
            return self._reject(Reason.EMPTY)
        lenders = [loan.lender for loan in loans]
        if len(set(lenders)) != len(lenders):
            return self._reject(Reason.DUPLICATE)
        if any(
            type(loan.amount) is not int
            or loan.amount <= 0
            or not (loan.lender is None or loan.lender in range(self.banks))
            or loan.lender == o.sender
            for loan in loans
        ):
            return self._reject(Reason.INVALID)
        borrowed, reserves = sum(loan.amount for loan in loans), self.reserves()
        if self._owes(o.sender) + borrowed > self.limits[o.sender]:
            return self._reject(Reason.OVER_LIMIT)
        from_central_bank = sum(loan.amount for loan in loans if loan.lender is None)
        if from_central_bank and self._owes_central_bank(o.sender) + from_central_bank > (
            self.backed(o.sender)
        ):
            return self._reject(Reason.UNBACKED)
        if any(loan.lender is not None and reserves[loan.lender] < loan.amount for loan in loans):
            return self._reject(Reason.UNFUNDED)
        if reserves[o.sender] + borrowed < o.amount:
            return self._reject(Reason.UNFUNDED)
        lines = tuple(line for loan in loans for line in _loan_lines(o.sender, loan, 1))
        self._append(time, Kind.LOAN, lines)
        self._append(time, Kind.SETTLEMENT, _settlement_lines(o), ((payment_id, Status.SETTLED),))
        self._append(time, Kind.FINALITY, (), ((payment_id, Status.FINAL),))
        return Receipt(self.version)

    def repay(self, time: int, borrower: int, loan: Loan) -> Receipt:
        """Pay back part or all of what one lender is owed."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        if borrower not in range(self.banks) or type(loan.amount) is not int or loan.amount <= 0:
            return self._reject(Reason.INVALID)
        owed = {d.lender: d.amount for d in self.debts(borrower)}
        if loan.amount > owed.get(loan.lender, 0):
            return self._reject(Reason.INVALID)
        if self.reserves()[borrower] < loan.amount:
            return self._reject(Reason.UNFUNDED)
        self._append(time, Kind.REPAYMENT, _loan_lines(borrower, loan, -1))
        return Receipt(self.version)

    def bonds(self, owner: int) -> Bonds:
        balances, b = self.state.balances, bank(owner)
        return Bonds(
            balances.get(Account(b, "bonds"), 0),
            balances.get(Account(b, "bonds_sent", CENTRAL_BANK), 0),
            balances.get(Account(b, "bonds_pledged", CENTRAL_BANK), 0),
            balances.get(Account(b, "bonds_returning", CENTRAL_BANK), 0),
        )

    def backed(self, borrower: int) -> int:
        """The most a bank could owe the central bank, given what it has pledged."""
        if self.collateral is None:
            return self.limits[borrower]
        return self.collateral.backs(self.bonds(borrower).pledged)

    def pledge(self, time: int, owner: int, amount: int) -> Receipt:
        """Send bonds to the central bank. They back nothing until `deliver` finds them there."""
        return self._send(time, owner, amount, pledging=True)

    def take_back(self, time: int, owner: int, amount: int) -> Receipt:
        """Ask for pledged bonds back. They stop backing loans at once."""
        return self._send(time, owner, amount, pledging=False)

    def deliver(self, time: int) -> Receipt:
        """Bonds that have been moving for long enough arrive."""
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        for move in sorted(m for m in self._moving if m[0] <= time):
            _, owner, amount, pledging = move
            self._append(time, Kind.DELIVERY, _arrival_lines(owner, amount, pledging))
            self._moving.remove(move)
        return Receipt(self.version)

    def close(self) -> Receipt:
        """Cutoff. Unpaid payments stay on the books as residual claims, and loans as loans."""
        if self.state.closed:
            return self._reject(Reason.CLOSED)
        unpaid = tuple(
            (pid, Status.RESIDUAL)
            for pid, status in self.state.status.items()
            if status in (Status.RECOGNIZED, Status.ELIGIBLE)
        )
        self._append(self.cutoff, Kind.CUTOFF, (), unpaid)
        return Receipt(self.version)

    def _send(self, time: int, owner: int, amount: int, *, pledging: bool) -> Receipt:
        if self._closed_at(time):
            return self._reject(Reason.CLOSED)
        if self.collateral is None or owner not in range(self.banks):
            return self._reject(Reason.INVALID)
        if type(amount) is not int or amount <= 0:
            return self._reject(Reason.INVALID)
        held = self.bonds(owner)
        if amount > (held.free if pledging else held.pledged):
            return self._reject(Reason.UNFUNDED)
        left = self.collateral.backs(held.pledged - amount)
        if not pledging and left < self._owes_central_bank(owner):
            return self._reject(Reason.UNBACKED)
        kind = Kind.PLEDGE if pledging else Kind.TAKE_BACK
        self._append(time, kind, _departure_lines(owner, amount, pledging))
        self._moving.append((time + self.collateral.wait, owner, amount, pledging))
        return Receipt(self.version)

    def _owes_central_bank(self, borrower: int) -> int:
        return sum(d.amount for d in self.debts(borrower) if d.lender is None)

    def _owes(self, borrower: int) -> int:
        return sum(d.amount for d in self.debts(borrower))

    def _append(
        self,
        time: int,
        kind: Kind,
        lines: tuple[Line, ...],
        transitions: tuple[tuple[str, Status], ...] = (),
        obligation: Obligation | None = None,
    ) -> None:
        record = Record(self.version, time, kind, lines, transitions, obligation)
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

    def _valid(self, o: Obligation) -> bool:
        return (
            bool(o.payment_id)
            and type(o.amount) is int
            and o.amount > 0
            and o.sender in range(self.banks)
            and o.receiver in range(self.banks)
            and o.sender != o.receiver
            and o.recognized_at <= o.release_at <= o.due_at <= self.cutoff
        )

    def _funded(self, batch: list[Obligation], mode: Mode) -> bool:
        reserves = list(self.reserves())
        if mode is Mode.ORDERED:
            for o in batch:
                if reserves[o.sender] < o.amount:
                    return False
                reserves[o.sender] -= o.amount
                reserves[o.receiver] += o.amount
            return True
        change: defaultdict[int, int] = defaultdict(int)
        for o in batch:
            change[o.sender] -= o.amount
            change[o.receiver] += o.amount
        return all(reserves[i] + delta >= 0 for i, delta in change.items())


def _opening_lines(opening: Opening) -> tuple[Line, ...]:
    lines = [Line(Account(CENTRAL_BANK, "securities"), sum(opening.reserves))]
    rows = zip(opening.reserves, opening.loans, opening.deposits, opening.equity, strict=True)
    for i, (reserves, loans, deposits, equity) in enumerate(rows):
        b, c = bank(i), customer(i)
        lines += [
            Line(Account(CENTRAL_BANK, "reserve_accounts", b), -reserves),
            Line(Account(b, "reserves"), reserves),
            Line(Account(b, "loans"), loans),
            Line(Account(b, "deposits"), -deposits),
            Line(Account(b, "equity"), -equity),
            Line(Account(c, "deposit"), deposits),
            Line(Account(c, "goods"), loans),
            Line(Account(c, "loans_payable"), -loans),
            Line(Account(c, "equity"), -deposits),
        ]
    return tuple(lines)


def _bond_lines(collateral: Collateral | None) -> tuple[Line, ...]:
    """Bonds are paid for with long-term funding, whose lender is not modeled."""
    if collateral is None:
        return ()
    lines = []
    for i, (owned, pledged) in enumerate(zip(collateral.bonds, collateral.pledged, strict=True)):
        lines += [
            Line(Account(bank(i), "bonds"), owned - pledged),
            Line(Account(bank(i), "bonds_pledged", CENTRAL_BANK), pledged),
            Line(Account(bank(i), "bond_funding"), -owned),
        ]
    return tuple(lines)


def _departure_lines(owner: int, amount: int, pledging: bool) -> tuple[Line, ...]:
    b = bank(owner)
    source = Account(b, "bonds") if pledging else Account(b, "bonds_pledged", CENTRAL_BANK)
    moving = "bonds_sent" if pledging else "bonds_returning"
    return Line(source, -amount), Line(Account(b, moving, CENTRAL_BANK), amount)


def _arrival_lines(owner: int, amount: int, pledging: bool) -> tuple[Line, ...]:
    b = bank(owner)
    target = Account(b, "bonds_pledged", CENTRAL_BANK) if pledging else Account(b, "bonds")
    moving = "bonds_sent" if pledging else "bonds_returning"
    return Line(Account(b, moving, CENTRAL_BANK), -amount), Line(target, amount)


def _recognition_lines(o: Obligation) -> tuple[Line, ...]:
    buyer, seller = customer(o.sender), customer(o.receiver)
    return (
        Line(Account(buyer, "goods"), o.amount),
        Line(Account(buyer, "trade_payable", seller), -o.amount),
        Line(Account(seller, "trade_receivable", buyer), o.amount),
        Line(Account(seller, "sales"), -o.amount),
    )


def _release_lines(o: Obligation) -> tuple[Line, ...]:
    payer, payee, buyer = bank(o.sender), bank(o.receiver), customer(o.sender)
    return (
        Line(Account(buyer, "payment_in_transit"), o.amount),
        Line(Account(buyer, "deposit"), -o.amount),
        Line(Account(payer, "deposits"), o.amount),
        Line(Account(payer, "interbank_payable", payee), -o.amount),
        Line(Account(payee, "interbank_receivable", payer), o.amount),
        Line(Account(payee, "pending_credit"), -o.amount),
    )


def _settlement_lines(o: Obligation) -> tuple[Line, ...]:
    payer, payee = bank(o.sender), bank(o.receiver)
    buyer, seller = customer(o.sender), customer(o.receiver)
    return (
        Line(Account(CENTRAL_BANK, "reserve_accounts", payer), o.amount),
        Line(Account(CENTRAL_BANK, "reserve_accounts", payee), -o.amount),
        Line(Account(payer, "interbank_payable", payee), o.amount),
        Line(Account(payer, "reserves"), -o.amount),
        Line(Account(payee, "reserves"), o.amount),
        Line(Account(payee, "interbank_receivable", payer), -o.amount),
        Line(Account(payee, "pending_credit"), o.amount),
        Line(Account(payee, "deposits"), -o.amount),
        Line(Account(buyer, "trade_payable", seller), o.amount),
        Line(Account(buyer, "payment_in_transit"), -o.amount),
        Line(Account(seller, "deposit"), o.amount),
        Line(Account(seller, "trade_receivable", buyer), -o.amount),
    )


def _loan_lines(borrower: int, loan: Loan, sign: int) -> tuple[Line, ...]:
    """The loan is made if `sign` is 1 and repaid if it is -1. Reserves move the other way."""
    b, x = bank(borrower), sign * loan.amount
    credited = (
        Line(Account(CENTRAL_BANK, "reserve_accounts", b), -x),
        Line(Account(b, "reserves"), x),
    )
    if loan.lender is None:
        return (
            *credited,
            Line(Account(CENTRAL_BANK, "loans_to_banks", b), x),
            Line(Account(b, "central_bank_borrowing", CENTRAL_BANK), -x),
        )
    lender = bank(loan.lender)
    return (
        *credited,
        Line(Account(CENTRAL_BANK, "reserve_accounts", lender), x),
        Line(Account(lender, "reserves"), -x),
        Line(Account(lender, "interbank_lending", b), x),
        Line(Account(b, "interbank_borrowing", lender), -x),
    )
