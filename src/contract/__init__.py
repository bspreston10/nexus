"""Shared interface between GAIA (state and settlement) and settlement policies (selection).

Policies receive an immutable `Snapshot` and return a `Proposal`. They hold no reference to the
ledger, so they cannot move money or see payments that have not been released.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Obligation:
    """A debt of `amount` minor units, owed by a customer of `sender` to one of `receiver`."""

    payment_id: str
    sender: int
    receiver: int
    amount: int
    recognized_at: int
    release_at: int
    due_at: int


@dataclass(frozen=True, slots=True)
class QueuedPayment:
    payment_id: str
    sender: int
    receiver: int
    amount: int
    released_at: int
    due_at: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything a policy may know. `queue` is oldest first; `reserves` is indexed by bank."""

    version: int
    time: int
    reserves: tuple[int, ...]
    queue: tuple[QueuedPayment, ...]


class Mode(StrEnum):
    ORDERED = "ordered"  # every prefix of the list must be funded
    SIMULTANEOUS = "simultaneous"  # only the end balances must be non-negative


@dataclass(frozen=True, slots=True)
class Proposal:
    snapshot_version: int
    policy_id: str
    payment_ids: tuple[str, ...]
    mode: Mode
    diagnostics: tuple[tuple[str, int | str], ...] = ()


class Reason(StrEnum):
    CLOSED = "closed"
    INVALID = "invalid"
    DUPLICATE = "duplicate"
    UNKNOWN = "unknown"
    UNAUTHORIZED = "unauthorized"
    WRONG_STATUS = "wrong_status"
    STALE = "stale"
    EMPTY = "empty"
    UNFUNDED = "unfunded"
    OVER_LIMIT = "over_limit"
    UNBACKED = "unbacked"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Receipt:
    """`reason` is None exactly when the request was accepted."""

    version: int
    reason: Reason | None = None

    @property
    def accepted(self) -> bool:
        return self.reason is None


class Policy(Protocol):
    @property
    def policy_id(self) -> str: ...

    def propose(self, snapshot: Snapshot) -> Proposal: ...
