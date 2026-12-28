"""python -m study.credit_study develop | test | verify | report

Runs the plan in docs/PLAN_CREDIT.md.
"""

import argparse
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from study import runner
from study.chaps_study import same_days, test_seed
from study.credit import DESCRIBE, HOUR, SOURCES, Cell, credit_lab, plan, source_hash
from study.limits import make
from study.limits_study import LEVEL, SOLVER, cut, day_table, minutes, rows, tail
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, grid, mean, pct, ratio, span
from study.stats import (
    GUARDRAIL,
    MATERIAL,
    Interval,
    conclusion,
    reduction,
    share_closed,
)

DEVELOPMENT = runner.ROOT / "results" / "credit-development"
RESULTS = runner.ROOT / "results" / "credit"
CHECK = runner.ROOT / "runs" / "credit-check"
CENTRAL, BANKS = SOURCES
AVOIDABLE = 0.25  # cleverer borrowing is worth building if it could avoid more than this share

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]
type What = tuple[str, float, str, int, int]  # policy, limit, who lends, split, hours


# Running


def arms(kind: str) -> list[What]:
    p = plan()
    rule, modest, large, hour = p["rule"], p["modest"], p["large"], p["last_loan_hours"]
    some = [(0.0, ""), (modest, CENTRAL), (large, CENTRAL)]
    both = [(policy, limit, who, 0, hour) for policy in (rule, SOLVER) for limit, who in some]
    if kind == "simple":
        return both
    every = [(rule, limit, CENTRAL, 0, hour) for limit in p["limits"]]
    every += both
    every += [(rule, limit, BANKS, 0, hour) for limit in (modest, large)]
    every += [(rule, limit, who, p["split"], hour) for limit, who in some]
    every += [(rule, x, CENTRAL, 0, h) for x in (modest, large) for h in p["other_hours"]]
    return list(dict.fromkeys(every))


def compared(what: What) -> bool:
    """Whether to find the least credit too: the simple rule at the large limit, split or whole."""
    p = plan()
    policy, limit, who, _, hours = what
    return (policy, limit, who, hours) == (p["rule"], p["large"], CENTRAL, p["last_loan_hours"])


def run(lab: Lab, seed: int, days: Mapping[str, Sequence[int]]) -> tuple[list[Row], list[Row]]:
    cells = [
        Cell(kind, seed, d, policy, limit, who, split, hours, kind == "chaps" and compared(what))
        for kind, chosen in days.items()
        for what in arms(kind)
        for policy, limit, who, split, hours in [what]
        for d in chosen
    ]
    features = [Cell(kind, seed, d, DESCRIBE) for kind, chosen in days.items() for d in chosen]
    return rows(lab, cells), rows(lab, features)


def run_development(lab: Lab) -> tuple[list[Row], list[Row]]:
    d = plan()["development"]
    days = range(d["first_day"], d["first_day"] + d["days"])
    return run(lab, d["seed"], {"chaps": days, "simple": days})


def run_test(lab: Lab) -> tuple[list[Row], list[Row]]:
    if "test" not in plan():
        raise SystemExit("the test days have not been fixed yet")
    t = plan()["test"]
    days = {k: range(t["first_day"], t["first_day"] + t[k]) for k in ("chaps", "simple")}
    return run(lab, test_seed(), days)


# Working out


def by_arm(found: Sequence[dict[str, str]]) -> dict[str, dict[What, Days]]:
    kinds: dict[str, dict[What, Days]] = {}
    for r in found:
        what = r["policy"], float(r["limit"]), r["source"], int(r["split"]), int(r["hours"])
        days = kinds.setdefault(r["kind"], {}).setdefault(what, {})
        if int(r["day"]) in days:
            raise ValueError(f"day {r['day']} appears twice for {what}")
        days[int(r["day"])] = r
    return kinds


def bought(none: Days, credit: Days) -> Interval:
    """Pound-hours of delay removed by each pound-hour of credit."""
    before, after, used = (
        column(d, name) for d, name in ((none, "waited"), (credit, "waited"), (credit, "in_use"))
    )
    # `share_closed` is (a - b) / (a - c), so this makes a - c the credit used.
    return share_closed(before, after, [b - u for b, u in zip(before, used, strict=True)])


def avoidable(credit: Days, level: float = 0.95) -> Interval:
    """The share of credit in use that a perfect schedule would not have needed, at most."""
    return reduction(column(credit, "in_use"), column(credit, "least"), level)


def helps(delay: Interval, worst: Interval) -> str:
    if delay.low > MATERIAL:
        if worst.high <= GUARDRAIL:
            return "A modest amount of credit helps materially"
        return "Credit cuts delay, but the bank-tail guardrail failed"
    if delay.low >= -MATERIAL and delay.high <= MATERIAL:
        return "A modest amount of credit makes no material difference"
    return "Inconclusive"


def worth_building(i: Interval) -> str:
    if i.high < AVOIDABLE:
        return "Forecasting and joint optimization are not worth building"
    if i.low > AVOIDABLE:
        return "Cleverer borrowing deserves a phase"
    return "Inconclusive"


def method_beats_money(method: Interval, money: Interval) -> str:
    if method.low > money.high:
        return "contradicted"
    return "not contradicted" if method.high < money.low else "left open"


# Reporting


def share(days: Days, name: str) -> str:
    return pct(ratio(days, name, "due_value"), 2)


def average_loan(days: Days, seconds: int) -> str:
    return pct(ratio(days, "in_use", "due_value") / seconds, 2)


def named(what: What) -> str:
    policy, limit, who, split, hours = what
    out = policy + (f", split at £{split}m" if split else "")
    if not limit:
        return f"{out}, no credit"
    late = "" if hours == plan()["last_loan_hours"] else f", last loan {hours} hours before close"
    return f"{out}, limit {limit:.0%} from {'the central bank' if who == CENTRAL else who}{late}"


def plain(i: Interval) -> str:
    return f"{i.estimate:.2f} ({i.low:.2f} to {i.high:.2f})"


def main_table(found: Mapping[What, Days], kind: str) -> str:
    none = found[plan()["rule"], 0.0, "", 0, plan()["last_loan_hours"]]
    length = make(kind, 0, 0).cutoff
    first = ("Policy", "Delay D", "Minutes per £", "Cut", "Bank tail, points", "On loan, average")
    header = (*first, "On loan, peak", "Unpaid at the close", "Days with unpaid loans")
    out = []
    for what, days in found.items():
        same = days is none
        out.append(
            (
                named(what),
                f"{mean(column(days, 'delay')):.4f}",
                f"{minutes(days):.1f}",
                "" if same else span(cut(none, days)),
                "" if same else span(tail(none, days), 2, ""),
                average_loan(days, length),
                share(days, "peak"),
                share(days, "unpaid"),
                str(sum(int(r["unpaid"]) > 0 for r in days.values())),
            )
        )
    return grid(header, out)


def cost_table(found: Mapping[What, Days]) -> str:
    rates = plan()["hourly_basis_points"]
    none = found[plan()["rule"], 0.0, "", 0, plan()["last_loan_hours"]]
    out = []
    for what, days in found.items():
        policy, limit, who, split, hours = what
        if (policy, who, split, hours) != (plan()["rule"], CENTRAL, 0, plan()["last_loan_hours"]):
            continue
        used = mean(column(days, "in_use")) / HOUR
        out.append(
            (
                f"{limit:.0%}",
                plain(bought(none, days)),
                *(f"£{used * rate / 10_000 / 1e6:.2f}m" for rate in rates),
            )
        )
    header = ("Limit", "Pound-hours of delay removed by each pound-hour of credit")
    return grid((*header, *(f"Cost a day at {r} basis points an hour" for r in rates)), out)


def write(folder: Path) -> Path:
    p = plan()
    kinds = by_arm(runner.read_rows(folder / "days.csv"))
    for found in kinds.values():
        same_days({named(what): days for what, days in found.items()})
    features = runner.read_rows(folder / "checks.csv")
    chaps, hour = kinds["chaps"], p["last_loan_hours"]
    none = chaps[p["rule"], 0.0, "", 0, hour]
    modest, solver = (chaps[x, p["modest"], CENTRAL, 0, hour] for x in (p["rule"], SOLVER))
    whole, split = (chaps[p["rule"], p["large"], CENTRAL, x, hour] for x in (0, p["split"]))
    first = cut(none, modest, LEVEL), tail(none, modest, LEVEL)
    second = cut(modest, solver, LEVEL), tail(modest, solver, LEVEL)
    third = avoidable(whole, LEVEL)
    simple = kinds["simple"]
    adds = []
    for kind, found in kinds.items():
        for limit in (0.0, p["modest"], p["large"]):
            who = CENTRAL if limit else ""
            a, b = (found[x, limit, who, 0, hour] for x in (p["rule"], SOLVER))
            adds.append((kind, f"{limit:.0%}", span(cut(a, b)), span(tail(a, b), 2, "")))
    out = [
        "# What intraday credit buys, and what it costs\n",
        "Generated by `python -m study.credit_study report`. Do not edit.\n",
        "Brackets hold 95% intervals from resampling whole days, unless another level is given. A "
        "positive cut is an improvement. Limits are shares of each bank's opening reserves. Loans "
        "are shares of the day's value.\n",
        "## The three tests, on CHAPS-like days\n",
        f"{len(none)} days. Intervals at {pct(LEVEL)}.\n",
        grid(
            ("Test", "Estimate", "Bank tail, points", "Finding"),
            [
                (f"1. Credit up to {p['modest']:.0%}, simple rule", span(first[0]),
                 span(first[1], 2, ""), helps(*first)),
                ("2. NEXUS with that credit, against the simple rule with it", span(second[0]),
                 span(second[1], 2, ""), conclusion(*second)),
                (f"3. Avoidable share of credit at {p['large']:.0%}", span(third), "",
                 worth_building(third)),
            ],
        ),
        "That money matters more than method is "
        f"**{method_beats_money(second[0], first[0])}**.\n",
        f"With payments split at £{p['split']}m, at most {span(avoidable(split))} of credit was "
        "avoidable (95%).\n",
        "## The days\n",
        day_table(features),
        "## CHAPS-like days\n",
        f"Cuts are against {p['rule']} with no credit.\n",
        main_table(chaps, "chaps"),
        "## What it costs\n",
        "For the payments simulated. Unpaid loans are not priced.\n",
        cost_table(chaps),
        f"The most one bank ever owed one other bank was £{largest(chaps, BANKS):,.2f}bn, and the "
        f"central bank £{largest(chaps, CENTRAL):,.2f}bn.\n",
        "## What NEXUS adds to the simple rule at the same limit\n",
        grid(("Days", "Limit", "Cut", "Bank tail, points"), adds),
        "## Simple days\n",
        f"{len(next(iter(simple.values())))} days.\n",
        main_table(simple, "simple"),
    ]  # fmt: skip
    path = folder / "summary.md"
    path.write_text("\n".join(out))
    return path


def largest(found: Mapping[What, Days], who: str) -> float:
    """In billions, at limits up to the large one."""
    most = [max(column(days, "exposure")) for what, days in found.items()
            if what[2] == who and what[1] <= plan()["large"]]  # fmt: skip
    return max(most) / 1e9


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.credit_study")
    parser.add_argument("step", choices=("develop", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step == "verify":
        unaltered(RESULTS, plan())
        with credit_lab(CHECK, args.processes) as lab:
            compare_tables(RESULTS, run_test(lab))
        shutil.rmtree(CHECK)  # so the next check starts afresh
        return
    steps = {"develop": (DEVELOPMENT, run_development), "test": (RESULTS, run_test)}
    if args.step in steps:
        folder, step = steps[args.step]
        with credit_lab(runner.ROOT / "runs" / folder.name, args.processes) as lab:
            save_tables(folder, step(lab), source_hash(), {"plan": plan()})
    for folder in (DEVELOPMENT, RESULTS):
        if (folder / "days.csv").exists():
            print(write(folder).read_text())


if __name__ == "__main__":
    main()
