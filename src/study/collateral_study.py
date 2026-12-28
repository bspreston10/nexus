"""python -m study.collateral_study develop | test | verify | report

Runs the plan in docs/PLAN_COLLATERAL.md.
"""

import argparse
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from study import runner
from study.chaps_study import same_days, test_seed
from study.collateral import UPFRONT, Cell, collateral_lab, loss_name, plan, source_hash
from study.limits import make
from study.limits_study import LEVEL, cut, day_table, minutes, rows, tail
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, grid, mean, pct, ratio, span
from study.stats import GUARDRAIL, MATERIAL, Interval, combined

DEVELOPMENT = runner.ROOT / "results" / "collateral-development"
RESULTS = runner.ROOT / "results" / "collateral"
CHECK = runner.ROOT / "runs" / "collateral-check"
SAVING = 0.25  # a saving of collateral is material above this share

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]
type What = tuple[float, int, float, bool, int]  # limit, wait, start, keep, split

NONE: What = (0.0, UPFRONT, 0.0, True, 0)


def upfront(limit: float, split: int = 0) -> What:
    return limit, UPFRONT, 0.0, True, split


def on_demand(
    limit: float, wait: int, start: float = 0.0, *, keep: bool = True, split: int = 0
) -> What:
    return limit, wait, start, keep, split


# Running


def arms(kind: str) -> list[What]:
    p = plan()
    limit, low, few = p["limit"], p["low_limit"], p["few_waits"]
    if kind == "simple":
        return [NONE, upfront(limit), *(on_demand(limit, w) for w in few)]
    every = [NONE, *(upfront(x) for x in p["upfront"])]
    every += [on_demand(limit, w) for w in p["waits"]]
    every += [on_demand(low, w) for w in few]
    every += [on_demand(limit, w, p["start"]) for w in few]
    every += [on_demand(limit, w, keep=False) for w in few]
    every += [upfront(limit, p["split"]), *(on_demand(limit, w, split=p["split"]) for w in few)]
    return list(dict.fromkeys(every))


def run(lab: Lab, seed: int, days: Mapping[str, Sequence[int]]) -> tuple[list[Row], list[Row]]:
    cells = [
        Cell(kind, seed, d, *what)
        for kind, chosen in days.items()
        for what in arms(kind)
        for d in chosen
    ]
    features = [Cell(kind, seed, d, describe=True) for kind, chosen in days.items() for d in chosen]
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
        keep = {"True": True, "False": False}[r["keep"]]
        what = float(r["limit"]), int(r["wait"]), float(r["start"]), keep, int(r["split"])
        days = kinds.setdefault(r["kind"], {}).setdefault(what, {})
        if int(r["day"]) in days:
            raise ValueError(f"day {r['day']} appears twice for {what}")
        days[int(r["day"])] = r
    return kinds


def saving(
    curve: Mapping[float, Days], arm: Days, name: str = "aside_peak", level: float = 0.95
) -> Interval:
    """How much less is set aside than by pledging at the start for the same delay.

    `curve` holds the days with everything pledged at the start, by limit and from no credit up.
    Between two limits, delay and collateral are taken to follow a straight line. An arm with no
    more delay than the highest limit is compared with that limit.
    """
    limits = sorted(curve)
    n = len(limits)
    columns = [column(curve[x], "delay") for x in limits]
    columns += [column(curve[x], name) for x in limits]
    columns += [column(arm, "delay"), column(arm, name)]

    def less(means: np.ndarray) -> np.ndarray:
        same = [np.interp(-m[2 * n], -m[:n], m[n : 2 * n]) for m in means]
        result: np.ndarray = 1 - means[:, 2 * n + 1] / np.array(same)
        return result

    return combined(less, *columns, level=level)


def saves(i: Interval) -> str:
    if i.low > SAVING:
        return "Pledging when needed saves collateral materially"
    if i.high < SAVING:
        return "No material saving of collateral"
    return "Inconclusive"


def matters(delay: Interval, worst: Interval, yes: str, no: str) -> str:
    if delay.low > MATERIAL:
        return (
            yes if worst.high <= GUARDRAIL else "Delay is cut, but the bank-tail guardrail failed"
        )
    if delay.low >= -MATERIAL and delay.high <= MATERIAL:
        return no
    return "Inconclusive"


def instant_matters(i: Interval) -> str:
    """Whether the idea that instant transfer is what matters survives the third test."""
    within = i.low >= -MATERIAL and i.high <= MATERIAL
    if within:
        return "contradicted"
    return "not contradicted" if i.low > MATERIAL else "left open"


# Reporting


def share(days: Days, name: str, seconds: int = 1) -> str:
    return pct(ratio(days, name, "due_value") / seconds, 2)


def named(what: What) -> str:
    limit, wait, start, keep, split = what
    end = f", split at £{split}m" if split else ""
    if not limit:
        return "No credit" + end
    if wait == UPFRONT:
        return f"All at the start, limit {limit:.0%}{end}"
    how = "at once" if not wait else f"in {wait} minutes"
    out = f"When needed, {how}, limit {limit:.0%}"
    if start:
        out += f", {start:.0%} at the start"
    return out + ("" if keep else ", taken back when not needed") + end


def main_table(found: Mapping[What, Days], kind: str) -> str:
    none, length = found[NONE], make(kind, 0, 0).cutoff
    first = ("How bonds are pledged", "Delay D", "Minutes per £", "Cut", "Bank tail, points")
    then = ("Set aside, average", "Set aside, sum of banks' peaks", "On loan, average")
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
                share(days, "aside", length),
                share(days, "aside_peak"),
                share(days, "in_use", length),
                share(days, "unpaid"),
            )
        )
    return grid((*first, *then, "Unpaid at the close"), out)


def speed_table(found: Mapping[What, Days]) -> str:
    p = plan()
    curve = {what[0]: found[what] for what in (NONE, *(upfront(x) for x in p["upfront"]))}
    instant = found[on_demand(p["limit"], 0)]
    out = []
    for wait in p["waits"]:
        days = found[on_demand(p["limit"], wait)]
        out.append(
            (
                f"{wait} minutes",
                span(saving(curve, days)),
                span(saving(curve, days, "aside")),
                span(cut(days, instant)) if wait else "",
                span(tail(days, instant), 2, "") if wait else "",
            )
        )
    header = ("Time to move", "Less set aside at banks' peaks, for the same delay")
    return grid(
        (*header, "The same, on average", "Delay cut by moving at once", "Bank tail, points"), out
    )


def loss_table(found: Mapping[What, Days]) -> str:
    p = plan()
    cases = [(fall, haircut) for haircut in p["other_haircuts"] for fall in p["price_falls"]]
    header = [f"Fall {fall:.0%}, haircut {haircut / 100:.1f}%" for fall, haircut in cases]
    out = []
    for what, days in found.items():
        if what != NONE:
            losses = (mean(column(days, loss_name(*case))) / 1e6 for case in cases)
            out.append((named(what), *(f"£{x:,.0f}m" for x in losses)))
    return grid(("How bonds are pledged", *header), out)


def write(folder: Path) -> Path:
    p = plan()
    kinds = by_arm(runner.read_rows(folder / "days.csv"))
    for found in kinds.values():
        same_days({named(what): days for what, days in found.items()})
    features = runner.read_rows(folder / "checks.csv")
    chaps, limit = kinds["chaps"], p["limit"]
    instant, brief, long = (chaps[on_demand(limit, w)] for w in p["few_waits"])
    curve = {what[0]: chaps[what] for what in (NONE, *(upfront(x) for x in p["upfront"]))}
    first = saving(curve, long, level=LEVEL)
    second = cut(long, instant, LEVEL), tail(long, instant, LEVEL)
    third = cut(brief, instant, LEVEL), tail(brief, instant, LEVEL)
    _, short_wait, long_wait = p["few_waits"]
    out = [
        "# How fast collateral can move\n",
        "Generated by `python -m study.collateral_study report`. Do not edit.\n",
        "Brackets hold 95% intervals from resampling whole days, unless another level is given. "
        "Limits are shares of each bank's opening reserves. Bonds are set aside from when they are "
        "sent until they are back, and are shown as shares of the day's value.\n",
        "## The three tests, on CHAPS-like days\n",
        f"{len(instant)} days. Intervals at {pct(LEVEL)}.\n",
        grid(
            ("Test", "Estimate", "Bank tail, points", "Finding"),
            [
                (f"1. Less set aside at banks' peaks, moving in {long_wait} minutes",
                 span(first), "", saves(first)),
                (f"2. Delay cut by moving at once, not in {long_wait} minutes", span(second[0]),
                 span(second[1], 2, ""),
                 matters(*second, "Speed matters", "Speed does not matter")),
                (f"3. Delay cut by moving at once, not in {short_wait} minutes", span(third[0]),
                 span(third[1], 2, ""),
                 matters(*third, "Being instant is worth something",
                         f"{short_wait} minutes is good enough")),
            ],
        ),
        f"That instant transfer is what matters is **{instant_matters(third[0])}**.\n",
        "## The days\n",
        day_table(features),
        "## The value of speed\n",
        f"With a limit of {limit:.0%} and pledges kept until the close.\n",
        speed_table(chaps),
        "## CHAPS-like days\n",
        "Cuts are against no credit.\n",
        main_table(chaps, "chaps"),
        "## What the lender could lose\n",
        "If the bank worst for the central bank failed at the close and its bonds then sold for "
        "less. Averages over all days.\n",
        loss_table(chaps),
        "## Simple days\n",
        f"{len(kinds['simple'][NONE])} days.\n",
        main_table(kinds["simple"], "simple"),
    ]  # fmt: skip
    path = folder / "summary.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.collateral_study")
    parser.add_argument("step", choices=("develop", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step == "verify":
        unaltered(RESULTS, plan())
        with collateral_lab(CHECK, args.processes) as lab:
            compare_tables(RESULTS, run_test(lab))
        shutil.rmtree(CHECK)  # so the next check starts afresh
        return
    steps = {"develop": (DEVELOPMENT, run_development), "test": (RESULTS, run_test)}
    if args.step in steps:
        folder, step = steps[args.step]
        with collateral_lab(runner.ROOT / "runs" / folder.name, args.processes) as lab:
            save_tables(folder, step(lab), source_hash(), {"plan": plan()})
    for folder in (DEVELOPMENT, RESULTS):
        if (folder / "days.csv").exists():
            print(write(folder).read_text())


if __name__ == "__main__":
    main()
