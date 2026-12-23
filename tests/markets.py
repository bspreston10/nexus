"""Small random queues, and brute-force facts about them. Shared by Gates 2 and 3."""

from collections.abc import Iterable, Sequence
from itertools import combinations
from random import Random

from helpers import CUTOFF

from contract import QueuedPayment, Snapshot

type Batch = frozenset[str]


def random_snapshot(
    rng: Random, prefix: str = "", most: int = 10, releases: Sequence[int] = range(6)
) -> Snapshot:
    n = rng.randint(2, 5)
    reserves = tuple(rng.randint(0, 15) for _ in range(n))
    queue = []
    for k in range(rng.randint(0, most)):
        sender, receiver = rng.sample(range(n), 2)
        amount, released = (
            rng.randint(1, 15),
            rng.choice(releases),
        )  # ties in release time are common
        queue.append(QueuedPayment(f"{prefix}{k}", sender, receiver, amount, released, CUTOFF))
    return snapshot(reserves, queue)


def snapshot(reserves: tuple[int, ...], queue: Iterable[QueuedPayment]) -> Snapshot:
    ordered = sorted(queue, key=lambda p: (p.released_at, p.payment_id))
    return Snapshot(1, CUTOFF, reserves, tuple(ordered))


def balances(s: Snapshot, batch: Batch) -> list[int]:
    return [
        reserve
        + sum(p.amount for p in s.queue if p.payment_id in batch and p.receiver == i)
        - sum(p.amount for p in s.queue if p.payment_id in batch and p.sender == i)
        for i, reserve in enumerate(s.reserves)
    ]


def payable(s: Snapshot, batch: Batch) -> bool:
    return min(balances(s, batch)) >= 0


def value(s: Snapshot, batch: Batch) -> int:
    return sum(p.amount for p in s.queue if p.payment_id in batch)


def every_payable(s: Snapshot) -> list[Batch]:
    ids = [p.payment_id for p in s.queue]
    batches = (frozenset(c) for k in range(len(ids) + 1) for c in combinations(ids, k))
    return [b for b in batches if payable(s, b)]
