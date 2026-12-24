"""Banks' costs against a day worked by hand, and the search against games with known answers."""

from collections.abc import Callable
from dataclasses import replace
from itertools import product

import numpy as np
import pytest
from helpers import CUTOFF, A, B, debt, opening

from gaia.economy import draw_day
from gaia.engine import run_day
from gaia.journal import Kind
from nexus.lsm import LsmPlus
from nexus.swap import Swap, best_placed
from study.reaction import (
    GROUPS,
    LEVELS,
    TOLERANCE,
    Cell,
    Profile,
    bank_levels,
    bank_totals,
    base,
    cells_at,
    costs,
    expected_value,
    mover,
    moves,
    reserve_share,
    run_cell,
    savings,
    settle,
    with_reserves,
)

TOP = len(LEVELS) - 1


def test_costs_of_a_day_worked_by_hand() -> None:
    debts = [
        debt("late", A, B, 6, at=100),  # settles at 300, after 200
        debt("never", A, B, 9, at=200),  # A has 1 left, so it waits 800
        debt("back", B, A, 2, at=400),  # settles at 600, after 200
    ]
    run = run_day(opening(7, 1), debts, (300, 600, CUTOFF), CUTOFF, LsmPlus())
    waited, unpaid, due = bank_totals(run.ledger.journal, 2, CUTOFF)
    assert waited == [6 * 200 + 9 * 800, 2 * 200]
    assert (unpaid, due) == ([9, 0], [15, 2])
    row = {"held": [7, 1], "waited": waited, "unpaid": unpaid}
    assert costs(row, 2, CUTOFF).tolist() == pytest.approx([14 + 8.4, 2 + 0.4])
    assert costs(row, 2, CUTOFF, unpaid=1).tolist() == pytest.approx([14 + 8.4 + 9, 2 + 0.4])


@pytest.mark.parametrize("day", range(3))
def test_costs_match_a_separate_calculation(day: int) -> None:
    levels = tuple(float(x) for x in np.random.default_rng(day).choice(LEVELS, 20))
    s = replace(base(), seed=1)
    row = run_cell(Cell("Swap, best-placed receiver", 1, day, levels))
    drawn = with_reserves(draw_day(s, day), s, levels)
    policy = Swap(best_placed)
    run = run_day(drawn.opening, drawn.obligations, s.decision_times, s.day_seconds, policy)
    end = {o.payment_id: s.day_seconds for o in drawn.obligations}
    paid = set()
    for r in run.ledger.journal:
        if r.kind is Kind.SETTLEMENT:
            for pid, _ in r.transitions:
                end[pid] = r.time
                paid.add(pid)
    for bank in range(s.banks):
        mine = [o for o in drawn.obligations if o.sender == bank]
        assert row["waited"][bank] == sum(
            o.amount * (end[o.payment_id] - o.release_at) for o in mine
        )
        assert row["unpaid"][bank] == sum(o.amount for o in mine if o.payment_id not in paid)
    possible = sum(o.amount * (s.day_seconds - o.release_at) for o in drawn.obligations)
    assert row["delay"] == pytest.approx(sum(row["waited"]) / possible)


def test_four_percent_for_everyone_is_v1s_base_case() -> None:
    s = base()
    day = draw_day(s, 1000)
    assert with_reserves(day, s, bank_levels((8, 8, 8))) == day
    assert LEVELS[8] == 4
    assert reserve_share((8, 8, 8)) == pytest.approx(4)


def test_reserves_follow_the_levels_and_payments_do_not_change() -> None:
    s = base()
    day = draw_day(s, 3)
    changed = with_reserves(day, s, bank_levels((4, 0, 14)))
    assert changed.obligations == day.obligations
    share = 100 * np.array(changed.opening.reserves) / expected_value(s)
    assert share == pytest.approx([1] * 3 + [0] * 5 + [16] * 12)
    assert sum(with_reserves(day, s, bank_levels((0, 0, 0))).opening.reserves) == 0


def test_a_move_changes_one_bank_by_one_level() -> None:
    profile = (0, 5, TOP)
    assert [(m.group, m.step) for m in moves(profile)] == [(0, 1), (1, -1), (1, 1), (2, -1)]
    for day in range(60):
        stay, *moved = cells_at("LSM+", 1, day, profile)
        assert stay.levels == bank_levels(profile)
        for m, cell in zip(moves(profile), moved, strict=True):
            different = [i for i in range(20) if cell.levels[i] != stay.levels[i]]
            assert different == [mover(m.group, day)]
            assert cell.levels[different[0]] == LEVELS[profile[m.group] + m.step]
    for g, group in enumerate(GROUPS):
        assert {mover(g, day) for day in range(60)} == set(group)


def test_savings_are_the_movers_own_share_of_cost() -> None:
    size = expected_value(base())
    seconds = base().day_seconds
    profile = (8, 8, 8)

    def row(waits: float, bank: int | None = None, own: float = 0) -> dict[str, list[float]]:
        waited = [waits * v * seconds for v in size]
        if bank is not None:
            waited[bank] = own * size[bank] * seconds
        return {"held": [0.0] * 20, "waited": waited, "unpaid": [0.0] * 20}

    by_day = {}
    for day in (0, 1):
        rows = [row(0.5)]
        for m in moves(profile):  # moving up helps group 0 by a fifth. Others move without gain
            helps = m.group == 0 and m.step == 1
            rows.append(row(0.9, mover(m.group, day), 0.4 if helps else 0.5))
        by_day[day] = rows
    found = savings(by_day, profile, price=1)
    assert found[0] == pytest.approx({-1: 0, 1: 0.2})
    assert found[1] == found[2] == pytest.approx({-1: 0, 1: 0})


def game(cost: Callable[[int, Profile], float]) -> Callable[[Profile], list[dict[int, float]]]:
    """Savings in a game where group g pays cost(g, profile)."""

    def at(profile: Profile) -> list[dict[int, float]]:
        found = []
        for g, k in enumerate(profile):
            stay = cost(g, profile)
            options = {}
            for step in (-1, 1):
                if 0 <= k + step <= TOP:
                    other = (*profile[:g], k + step, *profile[g + 1 :])
                    options[step] = 1 - cost(g, other) / stay
            found.append(options)
        return found

    return at


def test_the_search_finds_the_only_settled_outcome() -> None:
    # Each group wants less when the others hold more, as when banks lean on others' reserves.
    def cost(g: int, p: Profile) -> float:
        others = sum(p) - p[g]
        return 20 + (p[g] - ((6.7, 5.3, 8.8)[g] - 0.3 * others)) ** 2

    at = game(cost)
    everything = list(product(range(TOP + 1), repeat=3))
    settled = [p for p in everything if max(max(o.values()) for o in at(p)) <= TOLERANCE]
    assert settled == [(4, 2, 7)]
    for start in ((4, 4, 4), (13, 13, 13), (0, 14, 7)):
        assert settle(at, start).profile == (4, 2, 7)


def test_the_search_can_end_in_either_of_two_settled_outcomes() -> None:
    # Everyone wants to match the others' average, and the ends pull.
    def cost(g: int, p: Profile) -> float:
        others = (sum(p) - p[g]) / 2
        return 100 + (p[g] - (3 if others < 7 else 11)) ** 2

    assert settle(game(cost), (4, 4, 4)).profile == (3, 3, 3)
    assert settle(game(cost), (13, 13, 13)).profile == (11, 11, 11)


def test_the_search_admits_when_nothing_settles() -> None:
    # Group 0 wants to match group 1, which wants to be one level away.
    def cost(g: int, p: Profile) -> float:
        same = (p[0] - p[1]) % 2 == 0
        return (1 if same else 2) if g == 0 else (2 if same else 1) if g == 1 else 1 + p[2] / 100

    outcome = settle(game(cost), (4, 4, 0))
    assert outcome.profile is None
    assert len(outcome.path) > 1
