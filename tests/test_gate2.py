"""Gate 2: the baselines against exhaustive search on small random queues.

The searches below know the rules a batch must obey, not how the policies find one.
"""

from collections import Counter
from collections.abc import Iterable
from itertools import combinations, product
from random import Random

import pytest
from helpers import CUTOFF, debt, opening
from hypothesis import given, settings
from hypothesis import strategies as st

from contract import Policy, QueuedPayment, Snapshot
from gaia.engine import run_day
from gaia.journal import Status
from nexus.fifo import Fifo
from nexus.lsm import Lsm, LsmPlus

QUEUES = 10_000
SHARDS = 10

type Batch = frozenset[str]


def random_snapshot(rng: Random, prefix: str = "") -> Snapshot:
    n = rng.randint(2, 5)
    reserves = tuple(rng.randint(0, 15) for _ in range(n))
    queue = []
    for k in range(rng.randint(0, 10)):
        sender, receiver = rng.sample(range(n), 2)
        amount, released = rng.randint(1, 15), rng.randint(0, 5)  # ties in release time are common
        queue.append(QueuedPayment(f"{prefix}{k}", sender, receiver, amount, released, CUTOFF))
    return snapshot(reserves, queue)


def snapshot(reserves: tuple[int, ...], queue: Iterable[QueuedPayment]) -> Snapshot:
    ordered = sorted(queue, key=lambda p: (p.released_at, p.payment_id))
    return Snapshot(1, CUTOFF, reserves, tuple(ordered))


def chosen(policy: Policy, s: Snapshot) -> Batch:
    ids = policy.propose(s).payment_ids
    assert len(set(ids)) == len(ids)
    return frozenset(ids)


def balances(s: Snapshot, batch: Batch) -> list[int]:
    return [
        reserve
        + sum(p.amount for p in s.queue if p.payment_id in batch and p.receiver == i)
        - sum(p.amount for p in s.queue if p.payment_id in batch and p.sender == i)
        for i, reserve in enumerate(s.reserves)
    ]


def payable(s: Snapshot, batch: Batch) -> bool:
    return min(balances(s, batch)) >= 0


def by_sender(s: Snapshot) -> list[list[QueuedPayment]]:
    return [[p for p in s.queue if p.sender == i] for i in range(len(s.reserves))]


def order_respecting(s: Snapshot) -> list[Batch]:
    """Every batch that takes the first few payments of each bank's queue."""
    queues = by_sender(s)
    return [
        frozenset(p.payment_id for q, k in zip(queues, cut, strict=True) for p in q[:k])
        for cut in product(*(range(len(q) + 1) for q in queues))
    ]


def reachable_one_by_one(s: Snapshot) -> set[tuple[int, ...]]:
    """Every state reachable by paying single, funded payments in queue order."""
    queues = by_sender(s)
    start = (0,) * len(queues)
    seen, frontier = {start}, [start]
    while frontier:
        cut = frontier.pop()
        done = frozenset(p.payment_id for q, k in zip(queues, cut, strict=True) for p in q[:k])
        now = balances(s, done)
        for i, q in enumerate(queues):
            if cut[i] < len(q) and q[cut[i]].amount <= now[i]:
                step = (*cut[:i], cut[i] + 1, *cut[i + 1 :])
                if step not in seen:
                    seen.add(step)
                    frontier.append(step)
    return seen


def add_back_literally(s: Snapshot, batch: Batch) -> Batch:
    """LSM+ exactly as specified: rescan from the oldest after every addition."""
    while True:
        fits = (
            batch | {p.payment_id}
            for p in s.queue
            if p.payment_id not in batch and payable(s, batch | {p.payment_id})
        )
        bigger = next(fits, None)
        if bigger is None:
            return batch
        batch = bigger


def value(s: Snapshot, batch: Batch) -> int:
    return sum(p.amount for p in s.queue if p.payment_id in batch)


def best_value(s: Snapshot) -> int:
    ids = [p.payment_id for p in s.queue]
    batches = (frozenset(c) for k in range(len(ids) + 1) for c in combinations(ids, k))
    return max(value(s, b) for b in batches if payable(s, b))


def check(s: Snapshot) -> tuple[Batch, Batch, Batch]:
    fifo, lsm, plus = chosen(Fifo(), s), chosen(Lsm(), s), chosen(LsmPlus(), s)

    cuts = reachable_one_by_one(s)
    furthest = tuple(max(c[i] for c in cuts) for i in range(len(s.reserves)))
    assert furthest in cuts, "one-by-one settlement should have a single furthest state"
    assert fifo == frozenset(
        p.payment_id for q, k in zip(by_sender(s), furthest, strict=True) for p in q[:k]
    )

    valid = [b for b in order_respecting(s) if payable(s, b)]
    assert lsm in valid
    assert all(b <= lsm for b in valid), "LSM missed a payable order-respecting batch"

    assert plus == add_back_literally(s, lsm)
    assert fifo <= lsm <= plus
    return fifo, lsm, plus


def relabel(s: Snapshot, order: list[int]) -> Snapshot:
    """The same market with banks renumbered, which changes who is processed first."""
    reserves = [0] * len(order)
    for old, new in enumerate(order):
        reserves[new] = s.reserves[old]
    queue = [
        QueuedPayment(p.payment_id, order[p.sender], order[p.receiver], p.amount, p.released_at, 0)
        for p in s.queue
    ]
    return snapshot(tuple(reserves), queue)


def side_by_side(x: Snapshot, y: Snapshot) -> Snapshot:
    """Two markets with no payments between them, in one snapshot."""
    shift = len(x.reserves)
    moved = [
        QueuedPayment(
            p.payment_id, p.sender + shift, p.receiver + shift, p.amount, p.released_at, 0
        )
        for p in y.queue
    ]
    return snapshot(x.reserves + y.reserves, [*x.queue, *moved])


def check_market(rng: Random) -> Counter[str]:
    s = random_snapshot(rng, "a")
    results = check(s)
    other = random_snapshot(rng, "b")
    order = list(range(len(s.reserves)))
    rng.shuffle(order)
    policies: tuple[Policy, ...] = (Fifo(), Lsm(), LsmPlus())
    for policy, result in zip(policies, results, strict=True):
        assert chosen(policy, relabel(s, order)) == result
        assert chosen(policy, side_by_side(s, other)) == result | chosen(policy, other)
    fifo, lsm, plus = (value(s, r) for r in results)
    return Counter(
        {
            "batching beats FIFO": lsm > fifo,
            "skipping beats LSM": plus > lsm,
            "optimum beats LSM+": best_value(s) > plus,
        }
    )


@settings(max_examples=100, deadline=None)
@given(st.randoms(use_true_random=False))
def test_baselines_match_exhaustive_search(rng: Random) -> None:
    check_market(rng)


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(SHARDS))
def test_gate_2(shard: int) -> None:
    size = QUEUES // SHARDS
    tally: Counter[str] = Counter()
    for seed in range(shard * size, (shard + 1) * size):
        tally += check_market(Random(f"gate2-{seed}"))
    print(f"\nshard {shard}: {size} queues, {dict(tally)}")
    # Queues where every policy agrees would prove little.
    assert len(tally) == 3 and min(tally.values()) > size // 20


@settings(max_examples=100, deadline=None)
@given(st.randoms(use_true_random=False))
def test_batch_policies_finish_any_day_each_bank_can_fund(rng: Random) -> None:
    """Why completion cannot be the primary outcome (decision D-1)."""
    n = rng.randint(2, 5)
    debts, net = [], [0] * n
    for k in range(rng.randint(1, 25)):
        sender, receiver = rng.sample(range(n), 2)
        amount = rng.randint(1, 15)
        debts.append(debt(f"p{k}", sender, receiver, amount, at=rng.randrange(CUTOFF)))
        net[sender] -= amount
        net[receiver] += amount
    enough = [max(0, -x) for x in net]
    for policy in (Lsm(), LsmPlus()):
        run = run_day(opening(*enough), debts, [250, 500, 750, CUTOFF], CUTOFF, policy)
        assert set(run.ledger.state.status.values()) == {Status.FINAL}
