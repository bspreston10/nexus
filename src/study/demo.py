"""python -m study.demo

Runs one simple day and one day built from published CHAPS figures under three policies, in under a
minute. They are the first days of the two tests, not picked for their results.
"""

from collections.abc import Sequence

from study import challenge, chaps_study, runner
from study.chaps import Cell, run_cell
from study.report import column, grid, pct
from study.stats import reduction

NAMES = {"LSM+": "LSM+", challenge.chosen(): "Better simple rule", "NEXUS": "NEXUS"}
KEPT = ("inputs", "journal")  # fingerprints of the day's payments and of everything that happened


def simple_day() -> list[runner.Row]:
    return runner.run_task(challenge.test_tasks()[0])[0]


def chaps_day() -> list[runner.Row]:
    s, seed, day = (
        chaps_study.main_setting(),
        chaps_study.test_seed(),
        chaps_study.test_days("main")[0],
    )
    return [run_cell(Cell(s, seed, day, policy)) for policy in NAMES]


def show(title: str, rows: Sequence[runner.Row], saved: Sequence[dict[str, str]]) -> str:
    """The day under each policy, then the whole test's average beside it."""
    delay = {r["policy"]: r["delay"] for r in rows}
    rule, nexus = challenge.chosen(), "NEXUS"
    tests = {p: {int(r["day"]): r for r in saved if r["policy"] == p} for p in NAMES}
    average = reduction(column(tests[rule], "delay"), column(tests[nexus], "delay"))
    same = all(r[k] == tests[r["policy"]][r["day"]][k] for r in rows for k in KEPT)
    table = grid(
        ("Policy", "Delay, 0 to 1", "Value settled by the close"),
        [
            (NAMES[r["policy"]], f"{r['delay']:.4f}", pct(r["settled_value"] / r["due_value"]))
            for r in rows
        ],
    )
    return (
        f"{title}: {rows[0]['due_count']:,} payments\n\n{table}\n"
        f"NEXUS cut delay by {pct(1 - delay[nexus] / delay[rule])} against the better simple rule "
        f"on this day, and by {pct(average.estimate)} over the test's {len(tests[nexus])} days.\n"
        f"Same payments and outcome as the saved test: {'yes' if same else 'no'}\n"
    )


def main() -> None:
    results = runner.ROOT / "results"
    print(show("Simple day", simple_day(), runner.read_rows(results / "challenge" / "days.csv")))
    saved = [r for r in runner.read_rows(results / "chaps" / "days.csv") if r["variant"] == "main"]
    print(show("Day built from published CHAPS figures", chaps_day(), saved))


if __name__ == "__main__":
    main()
