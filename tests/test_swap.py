"""The swap rule: cases worked by hand, then random queues against every possible batch."""

from collections import Counter
from random import Random

import pytest
from helpers import CUTOFF, A, B, C
from markets import balances, every_payable, payable, random_snapshot, snapshot, value

from contract import QueuedPayment, Snapshot
from nexus.lsm import LsmPlus
from nexus.swap import Method, Swap, best_placed, least_value, newest, smallest

METHODS: list[Method] = [newest, least_value, smallest, best_placed]
D = 3
QUEUES = 1_000


def queue(reserves: tuple[int, ...], *payments: tuple[str, int, int, int]) -> Snapshot:
    """Payments are listed oldest first."""
    return snapshot(
        reserves, [QueuedPayment(n, s, r, a, k, CUTOFF) for k, (n, s, r, a) in enumerate(payments)]
    )


def settled(s: Snapshot, method: Method, *, swaps: bool = True) -> str:
    return " ".join(Swap(method, swaps=swaps).propose(s).payment_ids)


# The plan's example. A holds 10 and is 9 short.
PLAN = queue((10, 0), ("w4", A, B, 4), ("x7", A, B, 7), ("y5", A, B, 5), ("z3", A, B, 3))


@pytest.mark.parametrize(
    ("method", "expected"),
    [
        (newest, "w4 y5"),  # drops 3, 5, 7. Adds 5
        (least_value, "w4 y5"),  # none covers 9, so drops 7, then 3 covers the last 2
        (smallest, "x7 z3"),  # drops 3, 4, 5. Adds 3
        (best_placed, "x7 z3"),  # one receiver, so the smallest payment leaves it the most
    ],
)
def test_the_example_in_the_plan(method: Method, expected: str) -> None:
    assert settled(PLAN, method) == expected


def test_a_swap_replaces_a_payment_with_a_larger_one() -> None:
    s = queue((8, 0), ("a5", A, B, 5), ("b8", A, B, 8))
    assert settled(s, newest) == "b8"  # drops the 8, then swaps the 5 for it
    assert settled(s, newest, swaps=False) == "a5"


def test_a_swap_may_not_leave_the_old_receiver_short() -> None:
    # B can pay C only with the 5 from A, so swapping that 5 for the 6 to D would strand B.
    s = queue((6, 0, 0, 0), ("ab", A, B, 5), ("bc", B, C, 5), ("ad", A, D, 6))
    assert settled(s, newest) == "ab bc"
    # When both payments go to B, B is not short and the swap is made.
    s = queue((6, 0, 0, 0), ("ab", A, B, 5), ("bc", B, C, 5), ("a2", A, B, 6))
    assert settled(s, newest) == "bc a2"


def test_the_swap_that_adds_most_is_made_first() -> None:
    # Keeps 2 and 3 with 3 to spare. 3 → 6 adds the most that fits and ends at 8, the best possible.
    # Starting with a smaller swap, 3 → 4, would get stuck at 3 and 4.
    s = queue((8, 0), ("a2", A, B, 2), ("b3", A, B, 3), ("c4", A, B, 4), ("d6", A, B, 6))
    assert settled(s, newest) == "a2 d6"


def test_the_bank_with_the_largest_shortfall_goes_first() -> None:
    # B is 3 short and C is 4 short. Starting with C unravels every payment, though starting with B
    # would have kept the pair of 5s.
    s = queue((0, 0, 0), ("p0", B, C, 3), ("p1", C, B, 5), ("p2", B, C, 5), ("p3", C, A, 7))
    assert settled(s, least_value) == ""


def test_methods_pick_different_payments() -> None:
    # A is 4 short. C has 9 spare and B nothing.
    s = queue((10, 0, 9), ("b2", A, B, 2), ("c5", A, C, 5), ("b4", A, B, 4), ("b3", A, B, 3))
    q, kept, left = s.queue, [0, 1, 2, 3], [-4, 9, 14]
    picks = [q[m(q, kept, left)].payment_id for m in METHODS]
    assert picks == ["b3", "b4", "b2", "c5"]


def test_ties_favour_the_older_payment() -> None:
    s = queue((5, 0), ("old", A, B, 5), ("new", A, B, 5))
    for method in METHODS:
        assert settled(s, method) == "old"


def test_lsm_plus_is_used_when_it_settles_more() -> None:
    # Found by search. The assertion below checks that the case really needs the safeguard.
    for seed in range(5_000):
        s = random_snapshot(Random(f"safeguard-{seed}"), most=8)
        p = Swap(least_value).propose(s)
        if dict(p.diagnostics)["used_lsm_plus"]:
            assert p.payment_ids == LsmPlus().propose(s).payment_ids
            return
    pytest.fail("no queue needed the safeguard")


@pytest.mark.gate
@pytest.mark.parametrize("method", METHODS)
def test_gate_5_against_every_batch(method: Method) -> None:
    tally: Counter[str] = Counter()
    for seed in range(QUEUES):
        s = random_snapshot(Random(f"gate5-{seed}"), most=12)
        p = Swap(method).propose(s)
        batch = frozenset(p.payment_ids)
        assert len(batch) == len(p.payment_ids)
        assert payable(s, batch)
        by_rule = frozenset(LsmPlus().propose(s).payment_ids)
        got, best = value(s, batch), max(value(s, b) for b in every_payable(s))
        assert value(s, by_rule) <= got <= best
        if not dict(p.diagnostics)["used_lsm_plus"]:
            assert not improvable(s, batch)
        tally += Counter(
            {
                "beats LSM+": got > value(s, by_rule),
                "best possible": got == best,
                "swapped": bool(dict(p.diagnostics)["swaps"]),
                "used LSM+": bool(dict(p.diagnostics)["used_lsm_plus"]),
            }
        )
    print(f"\n{method.__name__}: {dict(tally)}")
    assert tally["beats LSM+"] > QUEUES // 20
    assert tally["best possible"] < QUEUES  # otherwise the queues are too easy to tell


def improvable(s: Snapshot, batch: frozenset[str]) -> bool:
    """Whether one addition, or one swap within a bank, would still add value."""
    kept = [p for p in s.queue if p.payment_id in batch]
    for new in s.queue:
        if new.payment_id in batch:
            continue
        if new.amount <= balances(s, batch)[new.sender]:
            return True
        for old in kept:
            if old.sender == new.sender and old.amount < new.amount:
                swapped = batch - {old.payment_id} | {new.payment_id}
                if payable(s, swapped):
                    return True
    return False
