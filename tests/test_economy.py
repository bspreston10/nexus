from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from gaia.economy import draw_day, split
from gaia.scenario import load

BASE = Path(__file__).parent.parent / "scenarios" / "base.toml"
SMALL = replace(load(BASE), banks=5, mean_payments=200)


def test_same_seed_and_day_give_identical_inputs() -> None:
    assert draw_day(SMALL, 3).fingerprint == draw_day(SMALL, 3).fingerprint
    fingerprints = {draw_day(SMALL, i).fingerprint for i in range(5)}
    fingerprints.add(draw_day(replace(SMALL, seed=1), 0).fingerprint)
    assert len(fingerprints) == 6


def test_changing_one_source_of_randomness_leaves_the_others_alone() -> None:
    base = draw_day(SMALL, 0).obligations
    spread = draw_day(replace(SMALL, amount_log_sd=0.2), 0).obligations
    assert [o.amount for o in base] != [o.amount for o in spread]
    for name in ("sender", "receiver", "release_at"):
        assert [getattr(o, name) for o in base] == [getattr(o, name) for o in spread]
    calm = draw_day(replace(SMALL, shock_log_sd=0.0), 0).obligations
    assert [o.sender for o in base] != [o.sender for o in calm]
    assert [(o.amount, o.release_at) for o in base] == [(o.amount, o.release_at) for o in calm]


def test_changing_reserves_leaves_the_payments_alone() -> None:
    low, high = draw_day(SMALL, 0), draw_day(replace(SMALL, reserve_share=0.12), 0)
    assert low.obligations == high.obligations
    assert sum(low.opening.reserves) == round(0.04 * 200 * SMALL.mean_amount)
    assert sum(high.opening.reserves) == round(0.12 * 200 * SMALL.mean_amount)


def test_draws_match_the_stated_process() -> None:
    s = replace(load(BASE), shock_log_sd=0.0, amount_log_sd=0.5)
    payments = [o for i in range(20) for o in draw_day(s, i).obligations]
    n = len(payments)
    assert n == pytest.approx(20 * s.mean_payments, abs=4 * (20 * s.mean_payments) ** 0.5)
    assert np.mean([o.amount for o in payments]) == pytest.approx(s.mean_amount, rel=0.02)
    weights = 1 / np.arange(1, s.banks + 1)
    share = np.bincount([o.sender for o in payments], minlength=s.banks) / n
    assert share == pytest.approx(weights / weights.sum(), abs=0.01)
    assert all(o.sender != o.receiver and o.amount > 0 for o in payments)
    assert all(0 <= o.release_at < s.day_seconds for o in payments)


@given(
    st.integers(0, 10**13),
    st.lists(st.floats(0.001, 1000), min_size=1, max_size=30),
)
def test_split_is_exact_and_fair(total: int, weights: list[float]) -> None:
    parts = split(total, weights)
    assert sum(parts) == total
    for part, w in zip(parts, weights, strict=True):
        assert part >= 0
        assert part == pytest.approx(total * w / sum(weights), abs=1.01, rel=1e-9)


def test_scenario_file_must_list_every_setting(tmp_path: Path) -> None:
    path = tmp_path / "s.toml"
    path.write_text(BASE.read_text().replace("banks = 20", "bank = 20"))
    with pytest.raises(ValueError, match=r"missing \['banks'\], unknown \['bank'\]"):
        load(path)


def test_decisions_run_every_five_minutes_and_at_cutoff() -> None:
    assert SMALL.decision_times[:2] == (300, 600)
    assert len(SMALL.decision_times) == 120
    assert SMALL.decision_times[-1] == SMALL.day_seconds
    assert replace(SMALL, day_seconds=1000).decision_times == (300, 600, 900, 1000)
