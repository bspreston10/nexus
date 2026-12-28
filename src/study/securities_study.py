"""python -m study.securities_study develop | test | verify | report

Runs the plan in docs/PLAN_SECURITIES.md.
"""

import argparse
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from study import runner
from study.chaps_study import test_seed
from study.limits_study import LEVEL
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, grid, mean, pct, ratio, span
from study.securities import (
    APART,
    ONE,
    SIMPLE,
    SOLVER,
    Cell,
    bond_shares,
    dealer_shares,
    plan,
    securities_lab,
    source_hash,
)
from study.stats import GUARDRAIL, MATERIAL, Interval, difference, reduction, share_closed

DEVELOPMENT = runner.ROOT / "results" / "securities-development"
RESULTS = runner.ROOT / "results" / "securities"
CHECK = runner.ROOT / "runs" / "securities-check"

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]
type How = tuple[str, int, bool]  # policy, seconds between batches, credit
# Own means, covering, late clients, known from the start, largest trade
type Where = tuple[float, int, bool, bool, int]
type What = tuple[How, Where]


def base() -> Where:
    p = plan()
    return 1.0, p["settings"]["cover"], False, False, p["market"]["largest"]


def main_ways() -> list[How]:
    s = plan()["study"]
    ways: list[How] = [
        (policy, every, credit)
        for policy, every in ((ONE, 0), *((SIMPLE, s[x]) for x in ("often", "choice", "seldom")))
        for credit in (False, True)
    ]
    return [*ways, (SOLVER, s["choice"], False), (SOLVER, s["choice"], True), (APART, 0, False)]


def compared_ways() -> list[How]:
    """What the three tests need."""
    s = plan()["study"]
    ways: list[How] = [
        (policy, every, credit)
        for policy, every in ((ONE, 0), (SIMPLE, s["often"]))
        for credit in (False, True)
    ]
    return [*ways, (SIMPLE, s["choice"], False), (SOLVER, s["choice"], False)]


def variations() -> list[Where]:
    scarce, cover, _, _, largest = base()
    s = plan()["study"]
    out = [(x, cover, False, False, largest) for x in s["scarce"]]
    out += [(scarce, x, False, False, largest) for x in s["covers"]]
    out += [(scarce, cover, True, False, largest), (scarce, cover, False, True, largest)]
    return [*out, (scarce, cover, False, False, s["larger"])]


# Running


def run(lab: Lab, seed: int, first: int, days: int, few: int) -> tuple[list[Row], list[Row]]:
    """The main ways on every day, and the variations on the first few."""

    def cells(chosen: Sequence[What], count: int) -> list[Cell]:
        return [
            Cell(seed, d, policy, every, credit, scarce, cover, late, known, largest)
            for d in range(first, first + count)
            for (policy, every, credit), (scarce, cover, late, known, largest) in chosen
        ]

    wanted = cells([(how, base()) for how in main_ways()], days)
    varied = cells([(how, where) for where in variations() for how in compared_ways()], few)
    return plain(lab, wanted), plain(lab, varied)


def plain(lab: Lab, cells: Sequence[Cell]) -> list[Row]:
    return [{k: v for k, v in row.items() if k != "key"} for row in lab.run(cells)]


def run_development(lab: Lab) -> tuple[list[Row], list[Row]]:
    d = plan()["development"]
    return run(lab, d["seed"], d["first_day"], d["days"], d["few_days"])


def run_test(lab: Lab) -> tuple[list[Row], list[Row]]:
    if "test" not in plan():
        raise SystemExit("the test days have not been fixed yet")
    t = plan()["test"]
    return run(lab, test_seed(), t["first_day"], t["days"], t["few_days"])


# Working out


def by_arm(rows: Sequence[dict[str, str]]) -> dict[What, Days]:
    found: dict[What, Days] = {}
    yes = {"True": True, "False": False}
    for r in rows:
        how = r["policy"], int(r["every"]), yes[r["credit"]]
        where = (
            float(r["scarce"]),
            int(r["cover"]),
            yes[r["late"]],
            yes[r["known"]],
            int(r["largest"]),
        )
        days = found.setdefault((how, where), {})
        if int(r["day"]) in days:
            raise ValueError(f"day {r['day']} appears twice for {how}, {where}")
        days[int(r["day"])] = r
    if len({tuple(days) for days in found.values()}) != 1:
        raise ValueError("the arms do not have the same days")
    return found


def cut(a: Days, b: Days, level: float = 0.95) -> Interval:
    return reduction(column(a, "delay"), column(b, "delay"), level)


def tail(a: Days, b: Days, level: float = 0.95) -> Interval:
    return difference(column(a, "dealer_tail"), column(b, "dealer_tail"), level)


def verdict(delay: Interval, worst: Interval, yes: str, no: str) -> str:
    if delay.low > MATERIAL:
        return yes if worst.high <= GUARDRAIL else "Delay is cut, but the guardrail failed"
    if delay.low >= -MATERIAL and delay.high <= MATERIAL:
        return no
    return "Inconclusive"


def cleverness(i: Interval) -> str:
    """Whether the idea that money matters more than cleverness survives the third test."""
    if i.low > MATERIAL:
        return "contradicted"
    return "not contradicted" if i.high <= MATERIAL else "left open"


def pairs(found: Mapping[What, Days], where: Where) -> list[tuple[Days, Days]]:
    """What each of the three tests compares."""
    one, one_credit, batch, batch_credit, rule, solver = (
        found[how, where] for how in compared_ways()
    )
    return [(one, batch), (one_credit, batch_credit), (rule, solver)]


# Reporting


def named(how: How) -> str:
    policy, every, credit = how
    s = plan()["study"]
    if policy == APART:
        return "Bonds and money moving apart"
    out = "One by one" if policy == ONE else f"Together, every {every // 60} minutes"
    if policy == SOLVER:
        out += ", NEXUS"
    elif every and every == s["choice"]:
        out += ", simple rule"
    return out + (", with credit" if credit else "")


def place(where: Where) -> str:
    scarce, cover, late, known, largest = where
    usual, every, _, _, cap = base()
    if scarce != usual:
        return f"Dealers' own money and bonds x {scarce:.2g}"
    if cover != every:
        return f"Positions covered every {cover // 3600} hours" if cover else "Never covered"
    if late:
        return "Some clients deliver late"
    if known:
        return "Every trade known from the opening"
    return "Base case" if largest == cap else f"Trades of up to £{largest / 1e6:.0f}bn"


def main_table(found: Mapping[What, Days]) -> str:
    start = found[(ONE, 0, False), base()]
    header = ("How trades settle", "Delay D", "Minutes per £", "Cut", "Worst dealers, points")
    then = ("Settled by the close", "Peak credit", "Minutes exposed per £")
    out = []
    for how in main_ways():
        days = found[how, base()]
        same = days is start
        out.append(
            (
                named(how),
                f"{mean(column(days, 'delay')):.4f}",
                f"{ratio(days, 'waited', 'value') / 60:.1f}",
                "" if same else span(cut(start, days)),
                "" if same else span(tail(start, days), 2, ""),
                pct(ratio(days, "settled_value", "value")),
                f"£{mean(column(days, 'peak')) / 1e6:.2f}bn" if how[2] else "",
                f"{ratio(days, 'unmatched', 'value') / 60:.1f}",
            )
        )
    return grid((*header, *then), out)


def gain(a: Days, b: Days) -> str:
    """There is nothing to compare if, on some days, no trade waits at all."""
    return span(cut(a, b)) if all(column(a, "delay")) else "Almost nothing waits"


def variation_table(main: Mapping[What, Days], varied: Mapping[What, Days]) -> str:
    out = []
    for where in [base(), *variations()]:
        found = main if where == base() else varied
        shown = [gain(a, b) for a, b in pairs(found, where)]
        ways = compared_ways()
        out.append(
            (
                place(where),
                str(len(found[ways[0], where])),
                *shown,
                *(f"{mean(column(found[how, where], 'delay')):.4f}" for how in ways[:4]),
                pct(ratio(found[ways[2], where], "settled_value", "value")),
            )
        )
    header = ("Setting", "Days", "1. Offsetting, no credit", "2. Offsetting, credit", "3. NEXUS")
    delays = tuple(f"D: {named(how).lower()}" for how in compared_ways()[:4])
    return grid((*header, *delays, "Settled, together, no credit"), out)


def write(folder: Path) -> Path:
    found, varied = (by_arm(runner.read_rows(folder / x)) for x in ("days.csv", "checks.csv"))
    s, m = plan()["study"], plan()["market"]
    names = [
        (f"1. Together every {s['often'] // 60} minutes against one by one, no credit",
         "Offsetting matters", "Offsetting does not matter"),
        ("2. The same, with automatic credit", "Credit does not fully make up for offsetting",
         "Credit makes up for losing the offsetting"),
        (f"3. NEXUS against the simple rule, every {s['choice'] // 60} minutes, no credit",
         "Choosing trades well is worth it", "No material gain"),
    ]  # fmt: skip
    tests, results = [], []
    for (name, yes, no), (a, b) in zip(names, pairs(found, base()), strict=True):
        delay, worst = cut(a, b, LEVEL), tail(a, b, LEVEL)
        results.append(delay)
        tests.append((name, span(delay), span(worst, 2, ""), verdict(delay, worst, yes, no)))
    ways = compared_ways()
    one, credit, off, both = (column(found[how, base()], "delay") for how in ways[:4])
    alone = [span(share_closed(one, x, both)) for x in (off, credit)]
    some = found[ways[0], base()]
    solved = [found[(SOLVER, s["choice"], x), base()] for x in (False, True)]
    proven = [sum(column(d, "proven")) / sum(column(d, "decisions")) for d in solved]
    out = [
        "# What settling bond trades one by one costs\n",
        "Generated by `python -m study.securities_study report`. Do not edit.\n",
        "Brackets hold 95% intervals from resampling whole days, unless another level is given. A "
        "positive cut is an improvement. Money and bonds change hands together, except where they "
        "are said to move apart.\n",
        "## The three tests\n",
        f"{len(some)} days. Intervals at {pct(LEVEL)}.\n",
        grid(("Test", "Cut in delay", "Worst dealers, points", "Finding"), tests),
        f"That money matters more than cleverness is **{cleverness(results[2])}**.\n",
        f"Of the delay that settling together and credit remove between them, settling together "
        f"alone removes {alone[0]} and credit alone {alone[1]}.\n",
        "## The days\n",
        f"{mean(column(some, 'trades')):,.0f} trades a day worth "
        f"£{mean(column(some, 'value')) / 1e6:.1f}bn, covering trades included, between "
        f"{m['dealers']} dealers and {sum(m['clients'])} clients in {len(bond_shares())} bonds. "
        f"The dealers' concentration index is {1e4 * float((dealer_shares() ** 2).sum()):.0f}.\n",
        "## Every way of settling\n",
        "Cuts are against one by one without credit.\n",
        main_table(found),
        f"NEXUS proved its batch best in {pct(proven[0])} of decisions without credit and "
        f"{pct(proven[1])} with it.\n",
        "## Variations\n",
        "The three comparisons of the tests, in other settings.\n",
        variation_table(found, varied),
    ]  # fmt: skip
    path = folder / "summary.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.securities_study")
    parser.add_argument("step", choices=("develop", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step == "verify":
        unaltered(RESULTS, plan())
        with securities_lab(CHECK, args.processes) as lab:
            compare_tables(RESULTS, run_test(lab))
        shutil.rmtree(CHECK)  # so the next check starts afresh
        return
    steps = {"develop": (DEVELOPMENT, run_development), "test": (RESULTS, run_test)}
    if args.step in steps:
        folder, step = steps[args.step]
        with securities_lab(runner.ROOT / "runs" / folder.name, args.processes) as lab:
            save_tables(folder, step(lab), source_hash(), {"plan": plan()})
    for folder in (DEVELOPMENT, RESULTS):
        if (folder / "days.csv").exists():
            print(write(folder).read_text())


if __name__ == "__main__":
    main()
