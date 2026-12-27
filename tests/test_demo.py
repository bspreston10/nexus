"""The README's demo and chart agree with the saved results."""

import pytest

from study import chart, demo, runner

RESULTS = runner.ROOT / "results"


def test_the_chart_is_drawn_from_the_saved_results() -> None:
    assert chart.PATH.read_text() == chart.draw(chart.cuts())


def test_the_chaps_day_repeats_the_saved_test() -> None:
    rows = runner.read_rows(RESULTS / "chaps" / "days.csv")
    saved = [r for r in rows if r["variant"] == "main"]
    found = demo.chaps_day()
    assert "saved test: yes" in demo.show("Day", found, saved)
    found[-1]["journal"] = "something else"
    assert "saved test: no" in demo.show("Day", found, saved)


@pytest.mark.gate
def test_the_simple_day_repeats_the_saved_test() -> None:
    saved = runner.read_rows(RESULTS / "challenge" / "days.csv")
    assert "saved test: yes" in demo.show("Day", demo.simple_day(), saved)
