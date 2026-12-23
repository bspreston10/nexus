"""Liquidity-saving mechanisms: settle offsetting payments together, so receipts fund payments."""

import heapq

from contract import Mode, Proposal, QueuedPayment, Snapshot


class Lsm:
    """Start with the whole queue and drop the newest payment of any bank that ends short.

    The result is the largest payable batch that respects each bank's queue order, whichever
    short bank is handled first (docs/RESEARCH.md has the proof).
    """

    policy_id = "lsm"

    def propose(self, snapshot: Snapshot) -> Proposal:
        kept, dropped, _ = _offset(snapshot)
        return _proposal(snapshot, self.policy_id, kept, (("dropped", len(dropped)),))


class LsmPlus:
    """Run `Lsm`, then keep adding back the oldest dropped payment that fits, until none does.

    Unlike `Lsm`, this lets a payment pass an older one from the same bank.
    """

    policy_id = "lsm+"

    def propose(self, snapshot: Snapshot) -> Proposal:
        queue = snapshot.queue
        kept, dropped, balances = _offset(snapshot)

        # Paying p can only make room for payments sent by p's receiver. So a payment that did not
        # fit is set aside until its sender is paid, instead of being tried again every time.
        waiting = list(dropped)  # ascending positions, which is already a valid heap
        set_aside: list[list[int]] = [[] for _ in balances]
        added = 0
        while waiting:
            k = heapq.heappop(waiting)
            p = queue[k]
            if p.amount > balances[p.sender]:
                set_aside[p.sender].append(k)
                continue
            balances[p.sender] -= p.amount
            balances[p.receiver] += p.amount
            kept.append(k)
            added += 1
            for retry in set_aside[p.receiver]:
                heapq.heappush(waiting, retry)
            set_aside[p.receiver].clear()
        diagnostics = (("dropped", len(dropped) - added), ("added_back", added))
        return _proposal(snapshot, self.policy_id, kept, diagnostics)


def _offset(snapshot: Snapshot) -> tuple[list[int], list[int], list[int]]:
    """Queue positions kept and dropped, both oldest first, and the resulting balances."""
    queue: tuple[QueuedPayment, ...] = snapshot.queue
    balances = list(snapshot.reserves)
    outgoing: list[list[int]] = [[] for _ in balances]
    for k, p in enumerate(queue):
        balances[p.sender] -= p.amount
        balances[p.receiver] += p.amount
        outgoing[p.sender].append(k)

    dropped: list[int] = []
    short = [i for i, balance in enumerate(balances) if balance < 0]
    while short:
        i = short.pop()
        while balances[i] < 0:
            # Opening reserves are never negative, so a short bank always has a payment to drop.
            k = outgoing[i].pop()
            p = queue[k]
            balances[i] += p.amount
            balances[p.receiver] -= p.amount
            dropped.append(k)
            if balances[p.receiver] < 0:
                short.append(p.receiver)
    return sorted(k for keep in outgoing for k in keep), sorted(dropped), balances


def _proposal(
    snapshot: Snapshot, policy_id: str, kept: list[int], diagnostics: tuple[tuple[str, int], ...]
) -> Proposal:
    ids = tuple(snapshot.queue[k].payment_id for k in sorted(kept))
    return Proposal(snapshot.version, policy_id, ids, Mode.SIMULTANEOUS, diagnostics)
