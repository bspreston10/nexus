"""The second test's own parts: the check averaged over both tests, and the early stop."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from study import reaction, reaction_retest, reaction_study
from study.reaction import base, cells_at, moves, savings, source_hash
from study.report import pct

ARMS = ("LSM+", "Swap, smallest", "LSM")  # LSM stands in for NEXUS, which is slow
LEVEL = (8, 7, 6)
PRICE = 0.75


@pytest.fixture(scope="module")
def lab(tmp_path_factory: pytest.TempPathFactory) -> Iterator[reaction.Lab]:
    """Keeps each simulated day for the other tests."""
    with reaction.Lab(tmp_path_factory.mktemp("lab"), 2) as lab:
        yield lab


@pytest.fixture
def small(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: reaction.Lab) -> Path:
    """Both tests on a few days, with the first already saved."""
    levels = {a: [list(LEVEL)] for a in ARMS}
    first = {"simple_rule": ARMS[1], "test": {"first_day": 0, "days": 2, "settled": levels}}
    second = {"test": {"first_day": 10, "days": 2, "check_days": 4, "settled": levels}}
    ready = source_hash()
    monkeypatch.setattr(reaction, "source_hash", lambda: ready)
    for module in (reaction_study, reaction_retest):
        monkeypatch.setattr(module, "source_hash", lambda: ready)
        monkeypatch.setattr(module, "policies", lambda: ARMS)
        monkeypatch.setattr(module, "chosen_price", lambda: PRICE)
    for module in (reaction, reaction_study):
        monkeypatch.setattr(module, "plan", lambda: first)
    monkeypatch.setattr(reaction_retest, "plan", lambda: second)
    monkeypatch.setattr(reaction_study, "TEST", tmp_path / "first")
    monkeypatch.setattr(reaction_retest, "RESULTS", tmp_path / "second")
    monkeypatch.setattr(reaction_retest, "CHECK", tmp_path / "check")
    reaction_study.save_test(reaction_study.test_rows(lab))
    return tmp_path


def test_the_check_is_averaged_over_both_tests_and_the_repeat_matches(
    small: Path,
    lab: reaction.Lab,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(reaction_retest, "TOLERANCE", 10)  # so that the test runs to the end
    days, checks = reaction_retest.run_test(lab)
    # The first test's days, then the second's.
    both = {d: lab.run(cells_at("LSM", base().seed, d, LEVEL)) for d in (0, 1, 10, 11)}
    long = {d: lab.run(cells_at(ARMS[1], base().seed, d, LEVEL)) for d in range(10, 14)}
    assert [(r["policy"], r["day"]) for r in days] == [
        (p, d) for p in (ARMS[1], ARMS[2], ARMS[0]) for d in (10, 11)
    ]
    reaction_retest.save(days, checks)

    text = reaction_retest.write().read_text()
    found = reaction_retest.each_move(
        [*checks, *reaction_retest.first_test([("LSM", LEVEL)])], PRICE
    )
    assert list(found["LSM", LEVEL])[:2] == ["3 largest, less", "3 largest, more"]
    for policy, rows in (("LSM", both), (ARMS[1], long)):
        expected = [x for group in savings(rows, LEVEL, PRICE) for x in group.values()]
        measured = [x.estimate for x in found[policy, LEVEL].values()]
        assert len(expected) == len(moves(LEVEL)) == 6
        assert measured == pytest.approx(expected)
        assert f"| {policy} (4% / 3% / 2%) | 4 | {pct(max(expected), 2)} |" in text

    reaction_retest.verify(2)
    assert "checks.csv: 60 rows reproduced" in capsys.readouterr().out
    altered = [r | {"waited_after": 1} if k == 30 else r for k, r in enumerate(checks)]
    reaction_retest.save(days, altered)
    with pytest.raises(SystemExit, match="1 of 60 rows differ"):
        reaction_retest.verify(2)
    reaction_retest.save(days, checks[:-1])
    with pytest.raises(SystemExit, match="60 rows, not 59"):
        reaction_retest.verify(2)


def test_nothing_else_runs_once_the_rule_fails(
    small: Path,
    lab: reaction.Lab,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(reaction_retest, "TOLERANCE", -10)
    days, checks = reaction_retest.run_test(lab)
    assert {r["policy"] for r in days + checks} == {ARMS[1]}
    assert len(checks) == 4 * 6
    reaction_retest.save(days, checks)
    text = reaction_retest.write().read_text()
    assert "Inconclusive" in text
    assert "| Swap, smallest (4% / 3% / 2%) | 4 |" in text
    reaction_retest.verify(2)
    assert "checks.csv: 24 rows reproduced" in capsys.readouterr().out


@pytest.mark.parametrize("loser", [ARMS[1], ARMS[2], ARMS[0]])
def test_the_verdict_needs_the_rule_and_nexus_to_be_settled(
    small: Path, lab: reaction.Lab, monkeypatch: pytest.MonkeyPatch, loser: str
) -> None:
    monkeypatch.setattr(reaction_retest, "TOLERANCE", 10)
    reaction_retest.save(*reaction_retest.run_test(lab))
    seen: list[bool] = []

    def judged(module: str, data: object, price: float, calm: bool, lines: object) -> list[str]:
        seen.append(calm)
        return [""]

    monkeypatch.setattr(reaction_retest, "judged", judged)
    real = reaction_retest.each_move

    def spoiled(checks: list[dict[str, object]], price: float) -> object:
        found = real(checks, price)
        for key, by_move in found.items():
            for move, x in by_move.items():
                by_move[move] = type(x)(11 if key[0] == loser else 0, 0, 0)
        return found

    monkeypatch.setattr(reaction_retest, "each_move", spoiled)
    reaction_retest.write()
    assert seen == [loser == "LSM+"]


def test_the_search_uses_its_own_days(lab: reaction.Lab) -> None:
    search = reaction_retest.LongSearch(lab)
    assert search.days == range(4000, 5000)
    assert json.dumps(search.plan["starts"]) == "[4, 13]"
