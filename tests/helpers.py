from collections.abc import Sequence

from contract import Mode, Obligation, Proposal, Snapshot
from gaia.ledger import Ledger, Opening

CUTOFF = 1000
A, B, C = 0, 1, 2


def opening(*reserves: int) -> Opening:
    n = len(reserves)
    return Opening(tuple(reserves), (10_000,) * n, (1_000,) * n)


def debt(pid: str, sender: int, receiver: int, amount: int, at: int = 0) -> Obligation:
    return Obligation(pid, sender, receiver, amount, at, at, CUTOFF)


def ledger_with(reserves: Sequence[int], debts: Sequence[Obligation]) -> Ledger:
    """A ledger whose queue holds every given debt."""
    ledger = Ledger(opening(*reserves), "test", CUTOFF)
    for d in debts:
        assert ledger.recognize(d).accepted
        assert ledger.release(d.release_at, d.payment_id, d.sender).accepted
    return ledger


def propose(ledger: Ledger, *ids: str, mode: Mode = Mode.SIMULTANEOUS) -> Proposal:
    return Proposal(ledger.version, "test", ids, mode)


class GreedyPolicy:
    """Pays anything it can, oldest first. A stand-in for tests, not a research baseline."""

    policy_id = "greedy"

    def __init__(self) -> None:
        self.seen: list[Snapshot] = []

    def propose(self, snapshot: Snapshot) -> Proposal:
        self.seen.append(snapshot)
        reserves, chosen = list(snapshot.reserves), []
        for p in snapshot.queue:
            if reserves[p.sender] >= p.amount:
                reserves[p.sender] -= p.amount
                reserves[p.receiver] += p.amount
                chosen.append(p.payment_id)
        return Proposal(snapshot.version, self.policy_id, tuple(chosen), Mode.ORDERED)
