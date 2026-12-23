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


class Ledger:
    def __init__(self, opening: Opening, policy_id: str, cutoff: int) -> None:
        self.banks = len(opening.reserves)
        self.total_reserves = sum(opening.reserves)
        self.policy_id = policy_id
        self.cutoff = cutoff
        self.state = State()
        self._journal: list[Record] = []
        self._append(0, Kind.OPENING, _opening_lines(opening))

    @property
    def version(self) -> int:
        return len(self._journal)

    @property
    def journal(self) -> tuple[Record, ...]:
        return tuple(self._journal)

    def reserves(self) -> tuple[int, ...]:
        balances = self.state.balances
        return tuple(balances[Account(bank(i), "reserves")] for i in range(self.banks))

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

    def close(self) -> Receipt:
        """Cutoff. Unpaid debts stay on the books as residual claims."""
        if self.state.closed:
            return self._reject(Reason.CLOSED)
        unpaid = tuple(
            (pid, Status.RESIDUAL)
            for pid, status in self.state.status.items()
            if status in (Status.RECOGNIZED, Status.ELIGIBLE)
        )
        self._append(self.cutoff, Kind.CUTOFF, (), unpaid)
        return Receipt(self.version)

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
