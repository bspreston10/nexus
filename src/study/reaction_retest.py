"""python -m study.reaction_retest search | test | verify | report

Runs the plan in docs/PLAN_REACTION_RETEST.md: the test in `reaction_study` again, on new days and
with far more of them to choose and check the simple rule's levels.
"""

import argparse
import csv
import json
import os
import shutil
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from study import reaction_study, runner
from study.reaction import (
    GROUPS,
    LEVELS,
    TOLERANCE,
    Cell,
    Lab,
    Profile,
    Search,
    base,
    cells_at,
    expected_value,
    mover,
    moves,
    source_hash,
)
from study.reaction_study import (
    chosen_price,
    judged,
    line,
    outcome,
    policies,
    read_test,
    record,
    recorded,
    search_table,
    settle_both,
)
from study.report import grid, pct
from study.stats import Interval, reduction

PLAN = runner.ROOT / "scenarios" / "retest.toml"
RESULTS = runner.ROOT / "results" / "reaction-retest"
CHECK = runner.ROOT / "runs" / "reaction-retest-check"

type Key = tuple[str, Profile]
type Row = dict[str, Any]


def plan() -> dict[str, Any]:
    return tomllib.loads(PLAN.read_text())


class LongSearch(Search):
    """The same search, on this plan's days."""

    def __init__(self, lab: Lab) -> None:
        super().__init__(lab)
        self.plan = plan()["search"]
        first = self.plan["first_day"]
        self.days = range(first, first + self.plan["days"])


def frozen() -> dict[str, list[Profile]]:
    test = plan()["test"]
    if "settled" not in test:
        raise SystemExit("no levels have been frozen yet")
    return {p: [tuple(x) for x in test["settled"][p]] for p in policies()}


# The test


def compare(key: Key, day: int, stay: Row, after: Row, bank: int, level: str) -> Row:
    """One row of `checks.csv`: what one bank held and waited before and after moving alone."""
    return {
        "policy": key[0],
        "profile": " ".join(map(str, key[1])),
        "day": day,
        "mover": bank,
        "level": level,
        "held": stay["held"][bank],
        "waited": stay["waited"][bank],
        "held_after": after["held"][bank],
        "waited_after": after["waited"][bank],
        "journal": stay["journal"][:16],
        "journal_after": after["journal"][:16],
    }


def run_outcomes(lab: Lab, policy: str) -> tuple[list[Row], list[Row]]:
    """Rows for `days.csv` and `checks.csv`."""
    test, seed = plan()["test"], base().seed
    shared, first = test["days"], test["first_day"]
    count = shared if policy == policies()[2] else test["check_days"]
    every: dict[tuple[Profile, int], list[Cell]] = {
        (x, d): cells_at(policy, seed, d, x)
        for x in frozen()[policy]
        for d in range(first, first + count)
    }
    lab.run(c for cells in every.values() for c in cells)
    days, checks = [], []
    for (profile, day), cells in every.items():
        stay, *moved = lab.run(cells)
        if day < first + shared:
            days.append(line(policy, profile, day, stay))
        for m, cell, after in zip(moves(profile), cells[1:], moved, strict=True):
            bank = mover(m.group, day)
            level = f"{cell.levels[bank]:g}"
            checks.append(compare((policy, profile), day, stay, after, bank, level))
    return days, checks


def run_test(lab: Lab) -> tuple[list[Row], list[Row]]:
    """The simple rule goes first. If its levels are not settled, NEXUS cannot change the verdict,
    so nothing else is run.
    """
    lsm, rule, nexus = policies()
    days, checks = run_outcomes(lab, rule)
    if all(settled(x.estimate) for x in largest(each_move(checks, chosen_price())).values()):
        for policy in (nexus, lsm):
            more_days, more_checks = run_outcomes(lab, policy)
            days += more_days
            checks += more_checks
    return days, checks


# Are the levels settled?


def settled(saving: float) -> bool:
    return saving <= TOLERANCE


def by_move(
    checks: Iterable[Mapping[str, Any]],
    choices: Sequence[float],
    costs: Callable[[Mapping[str, Any]], tuple[float, float]],
) -> dict[Key, dict[str, Interval]]:
    """What a bank saves on average by each one-step move, as a share of its cost. `costs` gives the
    moving bank's cost before and after, on a scale that suits banks of any size.
    """
    group_of = {b: g for g, group in enumerate(GROUPS) for b in group}
    before: dict[Key, dict[str, list[float]]] = {}
    after: dict[Key, dict[str, list[float]]] = {}
    for r in checks:
        profile = tuple(int(k) for k in str(r["profile"]).split())
        group = group_of[int(r["mover"])]
        way = "more" if float(r["level"]) > choices[profile[group]] else "less"
        move = f"{('3 largest', 'next 5', 'other 12')[group]}, {way}"
        for found, cost in zip((before, after), costs(r), strict=True):
            found.setdefault((r["policy"], profile), {}).setdefault(move, []).append(cost)
    return {
        key: {move: reduction(before[key][move], after[key][move]) for move in found}
        for key, found in before.items()
    }


def each_move(checks: Iterable[Mapping[str, Any]], price: float) -> dict[Key, dict[str, Interval]]:
    """Costs are divided by what the bank expects to send, as in `reaction.savings`."""
    s = base()
    size = expected_value(s)

    def costs(r: Mapping[str, Any]) -> tuple[float, float]:
        stay, moved = (
            (price * int(r[held]) + int(r[waited]) / s.day_seconds) / float(size[int(r["mover"])])
            for held, waited in (("held", "waited"), ("held_after", "waited_after"))
        )
        return stay, moved

    return by_move(checks, LEVELS, costs)


def largest(found: Mapping[Key, Mapping[str, Interval]]) -> dict[Key, Interval]:
    return {k: max(x.values(), key=lambda i: i.estimate) for k, x in found.items()}


def first_test(keys: Iterable[Key]) -> list[Row]:
    """The first test's one-bank moves at these levels, in the form of `checks.csv`."""
    data = read_test(reaction_study.TEST)
    return [
        compare(key, day, rows[0], after, int(after["mover"]), after["level"])
        for key in keys
        for day, rows in data[key].items()
        for after in rows[1:]
    ]


# Saving, repeating and reporting


TABLES = ("days.csv", "checks.csv")


def save_tables(
    folder: Path, tables: Sequence[Sequence[Row]], source: str, about: Mapping[str, Any]
) -> None:
    """Writes both tables and a manifest that says what made them."""
    folder.mkdir(parents=True, exist_ok=True)
    outputs = {}
    for name, rows in zip(TABLES, tables, strict=True):
        with (folder / name).open("w", newline="") as f:
            writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        outputs[name] = runner.file_hash(folder / name)
    manifest = {
        "source_sha256": source,
        "environment": runner.environment(),
        **about,
        "outputs": outputs,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


def unaltered(folder: Path, planned: Mapping[str, Any]) -> None:
    """Stops unless the saved tables and the plan are those of the test."""
    manifest = json.loads((folder / "manifest.json").read_text())
    for name, digest in manifest["outputs"].items():
        if runner.file_hash(folder / name) != digest:
            raise SystemExit(f"{name} is not the file the manifest describes")
    if manifest["plan"] != planned:
        raise SystemExit("the plan file has changed since the test")


def compare_tables(folder: Path, again: Sequence[Sequence[Row]]) -> None:
    """Stops unless every value of the repeat matches the saved one."""
    for name, rows in zip(TABLES, again, strict=True):
        saved = runner.read_rows(folder / name)
        if len(rows) != len(saved):
            raise SystemExit(f"{name}: {len(rows)} rows, not {len(saved)}")
        wrong = sum(runner.as_text(a) != b for a, b in zip(rows, saved, strict=True))
        if wrong:
            raise SystemExit(f"{name}: {wrong} of {len(saved)} rows differ")
        print(f"{name}: {len(saved)} rows reproduced exactly, journals included")


def save(days: Sequence[Row], checks: Sequence[Row]) -> None:
    save_tables(RESULTS, (days, checks), source_hash(), {"plan": plan(), "price": chosen_price()})


def verify(processes: int) -> None:
    """Run the test again from scratch and compare every value."""
    unaltered(RESULTS, plan())
    with Lab(CHECK, processes) as lab:
        compare_tables(RESULTS, run_test(lab))
    shutil.rmtree(CHECK)  # so the next check starts afresh


def write() -> Path:
    price = json.loads((RESULTS / "manifest.json").read_text())["price"]
    _, rule, nexus = policies()
    data = read_test(RESULTS)
    checks: list[Row] = [dict(r) for r in runner.read_rows(RESULTS / "checks.csv")]
    solver = [k for k in data if k[0] == nexus]
    alone = largest(each_move((r for r in checks if r["policy"] == nexus), price))
    both = [*checks, *first_test(solver)]
    found = each_move(both, price)
    most = largest(found)
    calm = bool(solver) and all(settled(most[k].estimate) for k in most if k[0] in (rule, nexus))
    lines = [
        "## Are the levels still settled?\n",
        f"What one bank saves by moving one level alone. The limit is {pct(TOLERANCE, 0)}. The "
        f"verdict needs {rule} and {nexus} to pass. {nexus}'s figures average this test's days "
        "with the first test's.\n",
        grid(
            ("Outcome", "Days", "Largest saving", "95% interval", "Settled"),
            [
                (
                    outcome(k),
                    str(len({int(r["day"]) for r in both if r["policy"] == k[0]})),
                    pct(x.estimate, 2),
                    f"{pct(x.low, 2)} to {pct(x.high, 2)}",
                    "yes" if settled(x.estimate) else "NO",
                )
                for k, x in most.items()
            ],
        ),
        *(f"{outcome(k)} on the new days alone: {pct(x.estimate, 2)}.\n" for k, x in alone.items()),
        "Every move:\n",
        grid(
            ("Outcome", "Who moves, and how", "Saving", "95% interval"),
            [
                (outcome(k), move, pct(x.estimate, 2), f"{pct(x.low, 2)} to {pct(x.high, 2)}")
                for k, by_move in found.items()
                for move, x in by_move.items()
            ],
        ),
    ]
    path = RESULTS / "summary.md"
    if solver:
        out = judged("study.reaction_retest", data, price, calm, lines)
    else:
        out = [
            "# When banks choose their own reserves\n",
            "Generated by `python -m study.reaction_retest report`. Do not edit.\n",
            f"**{rule} → {nexus}: Inconclusive.** The levels under {rule} are not settled, so "
            f"{nexus} was not run.\n",
            *lines,
        ]
    out[0] = "# When banks choose their own reserves: second test\n"
    path.write_text("\n".join(out))
    return path


def write_search() -> Path:
    lsm, rule, _ = policies()
    days = plan()["search"]["days"]
    out = [
        "# The second search for settled reserve levels\n",
        "Generated by `python -m study.reaction_retest report`. Do not edit.\n",
        f"{days:,} development days. Levels are for the 3 largest banks, the next 5 and the other "
        "12.\n",
        search_table([s for p in (rule, lsm) for s in recorded(p, RESULTS)]),
    ]
    path = RESULTS / "search.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.reaction_retest")
    parser.add_argument("step", choices=("search", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    lsm, rule, _ = policies()
    if args.step == "search":
        with Lab(runner.ROOT / "runs" / "reaction-retest-search", args.processes) as lab:
            search = LongSearch(lab)
            for policy in (rule, lsm):
                record(policy, settle_both(search, policy, chosen_price()), RESULTS)
    elif args.step == "test":
        with Lab(runner.ROOT / "runs" / "reaction-retest", args.processes) as lab:
            save(*run_test(lab))
    elif args.step == "verify":
        verify(args.processes)
        return
    if (RESULTS / "search.json").exists():
        print(write_search().read_text())
    if (RESULTS / "days.csv").exists():
        print(write().read_text())


if __name__ == "__main__":
    main()
