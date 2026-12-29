"""The interface for policies that choose which bond trades settle."""

from dataclasses import dataclass
from typing import Protocol

import numpy as np

from contract import Proposal

WHOLE = 10_000  # basis points


@dataclass(frozen=True, slots=True)
class Trade:
    """`buyer` pays `amount` minor units to `seller` for bonds of that market value."""

    trade_id: str
    buyer: int
    seller: int
    bond: int
    amount: int
    agreed_at: int
    ready_at: int  # from when it may settle


@dataclass(frozen=True, slots=True, eq=False)
class TradeSnapshot:
    """Everything a policy may know. The arrays cannot be written to.

    `queue` is in the order trades became ready. Only its last `fresh` trades are new since the
    last decision, and nothing else has changed since then.
    """

    version: int
    time: int
    money: np.ndarray  # by participant, less anything borrowed. No loan above its limit may grow
    bonds: np.ndarray  # by participant and bond, at market value
    queue: tuple[Trade, ...]
    fresh: int
    haircut: int | None  # in basis points. None if no new automatic credit is given


class TradePolicy(Protocol):
    policy_id: str

    def propose(self, snapshot: TradeSnapshot) -> Proposal: ...


def room(money: np.ndarray, bonds: np.ndarray, haircut: int | None) -> np.ndarray:
    """What each participant could still pay, times 10,000. Negative if it is short, or if it
    owes more than it could borrow now.

    With automatic credit, all of a participant's bonds back what it borrows, less the haircut.
    """
    left: np.ndarray = money * WHOLE
    return left if haircut is None else left + bonds.sum(axis=1) * (WHOLE - haircut)


def cost(haircut: int | None) -> int:
    """How much `room` a buyer uses for each unit it buys, and a seller gains."""
    return WHOLE if haircut is None else haircut
