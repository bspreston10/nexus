"""First in, first out: each bank pays its oldest payment first, one payment at a time."""

from collections import deque

from contract import Mode, Proposal, QueuedPayment, Snapshot


class Fifo:
    """Banks take turns in bank order, each paying until its oldest payment is unfunded.

    An unfunded payment blocks everything behind it. Turns repeat until nobody can pay, so a bank
    is retried after every receipt. Run at every release this is FIFO RTGS; run on a timetable it
    is FIFO at decision times.
    """

    policy_id = "fifo"

    def propose(self, snapshot: Snapshot) -> Proposal:
        reserves = list(snapshot.reserves)
        queues: list[deque[QueuedPayment]] = [deque() for _ in reserves]
        for p in snapshot.queue:
            queues[p.sender].append(p)

        paid: list[str] = []
        moved = True
        while moved:
            moved = False
            for sender, queue in enumerate(queues):
                while queue and queue[0].amount <= reserves[sender]:
                    p = queue.popleft()
                    reserves[sender] -= p.amount
                    reserves[p.receiver] += p.amount
                    paid.append(p.payment_id)
                    moved = True
        return Proposal(snapshot.version, self.policy_id, tuple(paid), Mode.ORDERED)
