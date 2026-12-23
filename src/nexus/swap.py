"""A simple rule that weighs value: drop, add back, then swap. No solver.

1. Drop. While any bank would end short, take the bank with the largest shortfall and drop one of
   its payments, picked by `method`.
2. Add back the largest dropped payment that fits, until none does.
3. Swap a kept payment for a larger dropped one from the same bank, taking the swap that adds the
   most value. Then return to step 2. Every swap adds value, so this ends.
4. Submit the LSM+ batch instead if that settles more.

When payments tie, the older one is favoured: it is kept or added first.
"""

from collections.abc import Callable, Sequence

from contract import Mode, Proposal, QueuedPayment, Snapshot
from nexus.lsm import LsmPlus

type Queue = Sequence[QueuedPayment]
# Picks which of a short bank's kept payments to drop, given everyone's balances.
type Method = Callable[[Queue, Sequence[int], Sequence[int]], int]


def newest(queue: Queue, kept: Sequence[int], balances: Sequence[int]) -> int:
    return max(kept)


def smallest(queue: Queue, kept: Sequence[int], balances: Sequence[int]) -> int:
    return min(kept, key=lambda k: (queue[k].amount, -k))


def least_value(queue: Queue, kept: Sequence[int], balances: Sequence[int]) -> int:
    """The smallest payment that covers the shortfall alone, or the largest if none does."""
    shortfall = -balances[queue[kept[0]].sender]
    enough = [k for k in kept if queue[k].amount >= shortfall]
    return smallest(queue, enough, balances) if enough else max(kept, key=lambda k: _size(queue, k))


def best_placed(queue: Queue, kept: Sequence[int], balances: Sequence[int]) -> int:
    """The payment whose receiver would be left with the most."""
    return max(kept, key=lambda k: (balances[queue[k].receiver] - queue[k].amount, k))


class Swap:
    policy_id = "swap"

    def __init__(self, method: Method, *, swaps: bool = True) -> None:
        self.method = method
        self.swaps = swaps

    def propose(self, snapshot: Snapshot) -> Proposal:
        queue = snapshot.queue
        balances = list(snapshot.reserves)
        kept: list[list[int]] = [[] for _ in balances]  # by sender
        dropped: list[list[int]] = [[] for _ in balances]

        def add(k: int) -> None:
            p = queue[k]
            balances[p.sender] -= p.amount
            balances[p.receiver] += p.amount
            kept[p.sender].append(k)

        def drop(k: int) -> None:
            p = queue[k]
            balances[p.sender] += p.amount
            balances[p.receiver] -= p.amount
            kept[p.sender].remove(k)
            dropped[p.sender].append(k)

        for k in range(len(queue)):
            add(k)
        while min(balances) < 0:
            # Opening reserves are never negative, so a short bank always has a payment to drop.
            short = balances.index(min(balances))
            drop(self.method(queue, kept[short], balances))

        swaps = 0
        while True:
            while (fits := _largest_that_fits(queue, dropped, balances)) is not None:
                dropped[queue[fits].sender].remove(fits)
                add(fits)
            pair = _best_swap(queue, kept, dropped, balances) if self.swaps else None
            if pair is None:
                break
            out, into = pair
            drop(out)
            dropped[queue[into].sender].remove(into)
            add(into)
            swaps += 1

        ids = tuple(queue[k].payment_id for k in sorted(k for bank in kept for k in bank))
        by_rule = LsmPlus().propose(snapshot).payment_ids
        fall_back = _value(snapshot, by_rule) > _value(snapshot, ids)
        return Proposal(
            snapshot.version,
            self.policy_id,
            by_rule if fall_back else ids,
            Mode.SIMULTANEOUS,
            (("swaps", swaps), ("used_lsm_plus", int(fall_back))),
        )


def _size(queue: Queue, k: int) -> tuple[int, int]:
    """Orders payments by amount. On a tie the newest is the maximum."""
    return queue[k].amount, k


def _largest_that_fits(
    queue: Queue, dropped: Sequence[Sequence[int]], balances: Sequence[int]
) -> int | None:
    fits = [k for i, ks in enumerate(dropped) for k in ks if queue[k].amount <= balances[i]]
    return max(fits, key=lambda k: (queue[k].amount, -k), default=None)


def _best_swap(
    queue: Queue,
    kept: Sequence[Sequence[int]],
    dropped: Sequence[Sequence[int]],
    balances: Sequence[int],
) -> tuple[int, int] | None:
    """The kept payment to drop and the larger one to add, or None if no swap adds value."""
    best, best_rank = None, (0, 0, 0)
    for i, outs in enumerate(kept):
        for into in dropped[i]:
            q = queue[into]
            for out in outs:
                p = queue[out]
                gain = q.amount - p.amount
                rank = (gain, -into, out)
                if gain <= 0 or gain > balances[i] or rank <= best_rank:
                    continue
                refund = q.amount if q.receiver == p.receiver else 0
                if balances[p.receiver] - p.amount + refund >= 0:
                    best, best_rank = (out, into), rank
    return best


def _value(snapshot: Snapshot, ids: tuple[str, ...]) -> int:
    chosen = set(ids)
    return sum(p.amount for p in snapshot.queue if p.payment_id in chosen)
