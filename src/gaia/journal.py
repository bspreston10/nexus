"""Double-entry journal. State is nothing more than the journal applied in order.

Amounts are signed integers in minor units: debits positive, credits negative.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any, NamedTuple

from contract import Obligation


class Account(NamedTuple):
    entity: str
    name: str
    counterparty: str = ""


class Line(NamedTuple):
    account: Account
    amount: int


CENTRAL_BANK = "central_bank"


def bank(i: int) -> str:
    return f"bank:{i}"


def customer(i: int) -> str:
    """The customers of bank i, treated as one entity."""
    return f"customer:{i}"


class Kind(StrEnum):
    OPENING = "opening"
    RECOGNITION = "recognition"
    RELEASE = "release"
    SETTLEMENT = "settlement"
    FINALITY = "finality"
    CUTOFF = "cutoff"
    LOAN = "loan"
    REPAYMENT = "repayment"
    PLEDGE = "pledge"
    TAKE_BACK = "take_back"
    DELIVERY = "delivery"
    TRADE = "trade"
    TERMS = "terms"
    FAILURE = "failure"


class Status(StrEnum):
    RECOGNIZED = "recognized"
    ELIGIBLE = "eligible"
    SETTLED = "settled"
    FINAL = "final"
    RESIDUAL = "residual"
    CANCELLED = "cancelled"


ALLOWED: dict[Status | None, frozenset[Status]] = {
    None: frozenset({Status.RECOGNIZED}),
    Status.RECOGNIZED: frozenset({Status.ELIGIBLE, Status.RESIDUAL, Status.CANCELLED}),
    Status.ELIGIBLE: frozenset({Status.SETTLED, Status.RESIDUAL, Status.CANCELLED}),
    Status.SETTLED: frozenset({Status.FINAL}),
    Status.FINAL: frozenset(),
    Status.RESIDUAL: frozenset(),
    Status.CANCELLED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class Record:
    seq: int
    time: int
    kind: Kind
    lines: tuple[Line, ...] = ()
    transitions: tuple[tuple[str, Status], ...] = ()
    obligation: Obligation | None = None  # terms, carried by recognition records only


class JournalError(Exception):
    """A record that would break the books. Always a defect, never a normal rejection."""


@dataclass(slots=True)
class State:
    balances: defaultdict[Account, int] = field(default_factory=lambda: defaultdict(int))
    status: dict[str, Status] = field(default_factory=dict)
    obligations: dict[str, Obligation] = field(default_factory=dict)
    released_at: dict[str, int] = field(default_factory=dict)
    records: int = 0
    time: int = 0
    closed: bool = False

    def apply(self, record: Record) -> None:
        """Validate the whole record first, so a bad one leaves the state untouched."""
        self._check(record)
        for account, amount in record.lines:
            self.balances[account] += amount
        for payment_id, status in record.transitions:
            self.status[payment_id] = status
        if record.obligation is not None:
            self.obligations[record.obligation.payment_id] = record.obligation
        if record.kind is Kind.RELEASE:
            self.released_at[record.transitions[0][0]] = record.time
        self.closed = self.closed or record.kind is Kind.CUTOFF
        self.records += 1
        self.time = record.time

    def _check(self, record: Record) -> None:
        if record.seq != self.records:
            raise JournalError(f"record {record.seq} arrived when {self.records} was expected")
        if record.time < self.time:
            raise JournalError(f"time ran backwards at record {record.seq}")
        if self.closed:
            raise JournalError("the journal is closed")
        totals: defaultdict[str, int] = defaultdict(int)
        for account, amount in record.lines:
            totals[account.entity] += amount
        unbalanced = sorted(entity for entity, total in totals.items() if total)
        if unbalanced:
            raise JournalError(f"record {record.seq} does not balance for {unbalanced}")
        if len({payment_id for payment_id, _ in record.transitions}) != len(record.transitions):
            raise JournalError(f"record {record.seq} moves a payment twice")
        for payment_id, new in record.transitions:
            old = self.status.get(payment_id)
            if new not in ALLOWED[old]:
                raise JournalError(f"{payment_id} cannot go from {old} to {new}")


def rebuild(records: Iterable[Record]) -> State:
    state = State()
    for record in records:
        state.apply(record)
    return state


def dumps(records: Iterable[Record]) -> str:
    """One canonical JSON object per line."""
    return "".join(
        json.dumps(asdict(r), sort_keys=True, separators=(",", ":")) + "\n" for r in records
    )


def loads(text: str) -> tuple[Record, ...]:
    return tuple(_record(json.loads(line)) for line in text.splitlines())


def _record(raw: dict[str, Any]) -> Record:
    return Record(
        seq=raw["seq"],
        time=raw["time"],
        kind=Kind(raw["kind"]),
        lines=tuple(Line(Account(*account), amount) for account, amount in raw["lines"]),
        transitions=tuple((pid, Status(status)) for pid, status in raw["transitions"]),
        obligation=Obligation(**raw["obligation"]) if raw["obligation"] else None,
    )


def fingerprint(records: Iterable[Record]) -> str:
    return hashlib.sha256(dumps(records).encode()).hexdigest()
