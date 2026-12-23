"""What happened on one day, worked out from the journal alone. Definitions: docs/SPEC.md."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from contract import Obligation
from gaia.journal import Kind, Record

OFTEN = 10  # a payment passed this many times counts as passed often


@dataclass(frozen=True, slots=True)
class DayMetrics:
    due_count: int
    settled_count: int
    due_value: int
    settled_value: int
    delay: float | None  # value-weighted, 0 to 1; None if nothing was due
    bank_tail: float | None  # mean delay of the worst tenth of sending banks
    committed: int  # total opening reserves
    drawn: int  # sum of each bank's largest fall below its opening reserves
    passed_max: int  # most times any payment was overtaken by a newer one from its bank
    passed_often: int  # payments overtaken at least OFTEN times


def measure(journal: Sequence[Record], opening_reserves: Sequence[int], cutoff: int) -> DayMetrics:
    due: dict[str, Obligation] = {}
    released: dict[str, int] = {}
    settled: dict[str, int] = {}
    reserves, lowest = list(opening_reserves), list(opening_reserves)
    for record in journal:
        if record.obligation is not None:
            due[record.obligation.payment_id] = record.obligation
        ids = [payment_id for payment_id, _ in record.transitions]
        if record.kind is Kind.RELEASE:
            released[ids[0]] = record.time
        elif record.kind is Kind.SETTLEMENT:
            for payment_id in ids:
                settled[payment_id] = record.time
                o = due[payment_id]
                reserves[o.sender] -= o.amount
                reserves[o.receiver] += o.amount
            # Balances inside a batch are not observed, only those it leaves behind.
            lowest = [min(pair) for pair in zip(lowest, reserves, strict=True)]

    waited, possible = [0] * len(reserves), [0] * len(reserves)
    for payment_id, r in released.items():
        o = due[payment_id]
        waited[o.sender] += o.amount * (settled.get(payment_id, cutoff) - r)
        possible[o.sender] += o.amount * (cutoff - r)
    by_bank = sorted(w / p for w, p in zip(waited, possible, strict=True) if p)
    worst = by_bank[-math.ceil(len(reserves) / 10) :]

    passed = times_passed(due, released, settled)
    return DayMetrics(
        due_count=len(due),
        settled_count=len(settled),
        due_value=sum(o.amount for o in due.values()),
        settled_value=sum(due[payment_id].amount for payment_id in settled),
        delay=sum(waited) / sum(possible) if by_bank else None,
        bank_tail=sum(worst) / len(worst) if worst else None,
        committed=sum(opening_reserves),
        drawn=sum(o - low for o, low in zip(opening_reserves, lowest, strict=True)),
        passed_max=max(passed.values(), default=0),
        passed_often=sum(n >= OFTEN for n in passed.values()),
    )


def times_passed(
    due: dict[str, Obligation], released: dict[str, int], settled: dict[str, int]
) -> dict[str, int]:
    """For each payment, how many newer ones from the same bank settled at an earlier decision."""
    queues: dict[int, list[str]] = {}
    for payment_id in sorted(released, key=lambda pid: (released[pid], pid)):
        queues.setdefault(due[payment_id].sender, []).append(payment_id)
    counts = {}
    for queue in queues.values():
        times = np.array([settled.get(pid, math.inf) for pid in queue])
        for k, payment_id in enumerate(queue):
            counts[payment_id] = int(np.count_nonzero(times[k + 1 :] < times[k]))
    return counts
