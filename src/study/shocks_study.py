"""python -m study.shocks_study develop | test | verify | report

Runs the plan in docs/PLAN_CONTAGION.md.
"""

import argparse
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from study import runner
from study.chaps_study import test_seed
from study.limits_study import LEVEL
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, grid, mean, pct, ratio, span
from study.securities import ONE, SIMPLE
from study.shocks import BACKUP, Cell, plan, shocks_lab, source_hash
from study.stats import MATERIAL, Interval, combined, difference, reduction

DEVELOPMENT = runner.ROOT / "results" / "shocks-development"
RESULTS = runner.ROOT / "results" / "shocks"
CHECK = runner.ROOT / "runs" / "shocks-check"
POINT = 0.01  # the plan's bar for knock-on damage: 1% of the value of a day's trades

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]


class How(NamedTuple):
    policy: str
    every: int  # seconds between batches
    credit: bool


class What(NamedTuple):
    """What goes wrong, as in `Cell`."""

    outage: int = 0
    haircut: int = 0
    group: str = "largest"
    fails: bool = False
    replace: int = -1
    scarce: float = 1.0


type Arm = tuple[How, What]


def ways() -> list[How]:
    s = plan()["settings"]
    often, seldom, last = s["often"], s["seldom"], s["last"]
    return [
        How(ONE, 0, True),
        *(How(SIMPLE, every, credit) for every in (often, seldom) for credit in (True, False)),
        How(SIMPLE, last, False),
    ]


def compared() -> tuple[How, How, How]:
    """One by one, together often, and once at the end of the day."""
    found = ways()
    return found[0], found[1], found[-1]


def backup() -> How:
    return How(BACKUP, plan()["settings"]["often"], True)


CALM, FAILURE = What(), What(fails=True)


def stop() -> What:
    return What(outage=plan()["settings"]["last"])


def both() -> What:
    return stop()._replace(fails=True)


def main_arms() -> list[Arm]:
    out = []
    for how in ways():
        shocks = (CALM, stop(), FAILURE, both()) if how.credit else (CALM, FAILURE)
        out += [(how, what) for what in shocks]
    return out


def terms_variations() -> list[What]:
    """Credit that comes back, gets dearer, or stops when dealers have less or more."""
    v = plan()["variations"]
    out = [What(outage=x) for x in v["outages"]] + [What(haircut=x) for x in v["haircuts"]]
    out += [stop()._replace(scarce=x) for x in v["scarce"]]
    return [*out, What(haircut=v["haircuts"][-1], scarce=v["scarce"][0])]


def failure_variations() -> list[What]:
    v = plan()["variations"]
    out = [FAILURE._replace(replace=x) for x in v["replace_after"]]
    out += [FAILURE._replace(group=x) for x in ("middle", "three")]
    return out + [FAILURE._replace(scarce=x) for x in v["scarce"]]


def calm(what: What) -> What:
    """The same days with nothing going wrong."""
    return What(group=what.group, scarce=what.scarce)


def varied_arms() -> list[Arm]:
    one, often, last = compared()
    out = [(how, what) for what in terms_variations() for how in (one, often)]
    out += [(backup(), what) for what in (stop(), both())]
    for what in failure_variations():
        if calm(what) != CALM:
            out += [(how, calm(what)) for how in (one, often, last)]
        out += [(how, what) for how in (one, often, last)]
        out += [(how, what._replace(outage=stop().outage)) for how in (one, often)]
    return out


# Running


def run(lab: Lab, seed: int, first: int, days: int, few: int) -> tuple[list[Row], list[Row]]:
    """The main arms on every day, and the variations on the first few."""

    def rows(arms: Sequence[Arm], count: int) -> list[Row]:
        cells = [
            Cell(seed, d, *how, **what._asdict())
            for d in range(first, first + count)
            for how, what in arms
        ]
        return [{k: v for k, v in row.items() if k != "key"} for row in lab.run(cells)]

    return rows(main_arms(), days), rows(varied_arms(), few)


def run_development(lab: Lab) -> tuple[list[Row], list[Row]]:
    d = plan()["development"]
    return run(lab, d["seed"], d["first_day"], d["days"], d["few_days"])


def run_test(lab: Lab) -> tuple[list[Row], list[Row]]:
    if "test" not in plan():
        raise SystemExit("the test days have not been fixed yet")
    t = plan()["test"]
    return run(lab, test_seed(), t["first_day"], t["days"], t["few_days"])


# Working out


def by_arm(rows: Sequence[dict[str, str]]) -> dict[Arm, Days]:
    found: dict[Arm, Days] = {}
    yes = {"True": True, "False": False}
    for r in rows:
        how = How(r["policy"], int(r["every"]), yes[r["credit"]])
        what = What(int(r["outage"]), int(r["haircut"]), r["group"], yes[r["fails"]],
                    int(r["replace"]), float(r["scarce"]))  # fmt: skip
        days = found.setdefault((how, what), {})
        if int(r["day"]) in days:
            raise ValueError(f"day {r['day']} appears twice for {how}, {what}")
        days[int(r["day"])] = r
    if len({tuple(days) for days in found.values()}) != 1:
        raise ValueError("the arms do not have the same days")
    return found


def left(days: Days) -> list[float]:
    """The share of value still unsettled at the close, on each day."""
    return shares(days, "unsettled", "value")


def others_left(days: Days) -> list[float]:
    """The same for trades that the group that fails has no part in."""
    return shares(days, "others_unsettled", "others_value")


def shares(days: Days, top: str, bottom: str) -> list[float]:
    return [a / b for a, b in zip(column(days, top), column(days, bottom), strict=True)]


def cut(a: Days, b: Days, level: float = 0.95) -> Interval:
    """How much less trades wait after the strike under b than under a."""
    return reduction(column(a, "delay_after"), column(b, "delay_after"), level)


def knock_on(before: Days, after: Days, level: float = 0.95) -> Interval:
    return difference(others_left(before), others_left(after), level)


def fragile(i: Interval) -> str:
    if i.low > MATERIAL:
        return "Settling one by one is fragile"
    if i.low >= -MATERIAL and i.high <= MATERIAL:
        return "Settling one by one is not fragile"
    return "Inconclusive"


def spreads(i: Interval) -> str:
    if i.high < POINT:
        return "The failure is contained"
    return "The failure spreads" if i.low > POINT else "Inconclusive"


def dangerous(i: Interval) -> str:
    if i.low > POINT:
        return "The fastest way is the more dangerous"
    if i.high < -POINT:
        return "The fastest way is the safer"
    if i.low >= -POINT and i.high <= POINT:
        return "No material difference"
    return "Inconclusive"


def three_tests(found: Mapping[Arm, Days]) -> tuple[Interval, Interval, Interval]:
    one, often, last = compared()
    fast = [others_left(found[one, what]) for what in (CALM, both())]
    slow = [others_left(found[last, what]) for what in (CALM, FAILURE)]
    return (
        cut(found[one, stop()], found[often, stop()], LEVEL),
        knock_on(found[often, CALM], found[often, FAILURE], LEVEL),
        combined(lambda m: (m[:, 1] - m[:, 0]) - (m[:, 3] - m[:, 2]), *fast, *slow, level=LEVEL),
    )


# Reporting


def named(how: How) -> str:
    s = plan()["settings"]
    if how.policy == BACKUP:
        return f"One by one, then every {how.every // 60} minutes if credit stops"
    if how.every == s["last"]:
        return "Together, once at the end of the day, no credit"
    out = "One by one" if how.policy == ONE else f"Together, every {how.every // 60} minutes"
    return out + (", with credit" if how.credit else ", no credit")


def setting(what: What) -> str:
    parts = []
    if what.scarce != 1:
        parts.append(f"Dealers' own money and bonds x {what.scarce:.2g}")
    if what.haircut:
        parts.append(f"haircut of {what.haircut / 100:.0f}%")
    if what.outage and what.outage != stop().outage:
        parts.append(f"credit back after {what.outage // 60} minutes")
    if what.replace >= 0:
        when = f"after {what.replace // 60} minutes" if what.replace else "at once"
        parts.append(f"lost trades replaced {when}")
    if what.group != "largest":
        name = {"middle": "a middle-sized dealer fails", "three": "the three largest dealers fail"}
        parts.append(name[what.group])
    text = ", ".join(parts) or "base case"
    return text[0].upper() + text[1:]


def wait(days: Days) -> str:
    """Minutes since the strike, over the value agreed after it."""
    return f"{ratio(days, 'waited_after', 'value_after') / 60:.1f}"


def points(i: Interval) -> str:
    return span(i, 2, "")


def main_table(found: Mapping[Arm, Days]) -> str:
    header = ("How trades settle", "Unsettled, nothing wrong", "Unsettled, credit stops",
              "Knock-on, largest dealer fails, points", "Knock-on, both, points",
              "Minutes per £ after the strike, nothing wrong", "Credit stops",
              "Open with the failed dealer")  # fmt: skip
    out = []
    for how in ways():
        start = found[how, CALM]
        has = how.credit
        out.append(
            (
                named(how),
                pct(mean(left(start)), 2),
                pct(mean(left(found[how, stop()])), 2) if has else "",
                points(knock_on(start, found[how, FAILURE])),
                points(knock_on(start, found[how, both()])) if has else "",
                wait(start),
                wait(found[how, stop()]) if has else "",
                f"£{mean(column(found[how, FAILURE], 'open_value')) / 1e6:.2f}bn",
            )
        )
    return grid(header, out)


def terms_table(main: Mapping[Arm, Days], varied: Mapping[Arm, Days]) -> str:
    one, often, _ = compared()
    out = []
    for what in [stop(), *terms_variations()]:
        source = main if what == stop() else varied
        a, b = source[one, what], source[often, what]
        shown = [pct(mean(left(x)), 2) for x in (a, b)]
        out.append((setting(what), str(len(a)), wait(a), wait(b), span(cut(a, b)), *shown))
    header = ("Setting", "Days", "Minutes per £ after the strike, one by one", "Every 2 minutes",
              "Cut", "Unsettled, one by one", "Every 2 minutes")  # fmt: skip
    return grid(header, out)


def failure_table(main: Mapping[Arm, Days], varied: Mapping[Arm, Days]) -> str:
    chosen = one, often, last = compared()
    out = []
    for what in [FAILURE, *failure_variations()]:
        source = main if what == FAILURE else varied
        start = {how: (main if calm(what) == CALM else varied)[how, calm(what)] for how in chosen}
        few = tuple(source[one, what])
        before = {how: {d: days[d] for d in few} for how, days in start.items()}
        twice = what._replace(outage=stop().outage)
        out.append(
            (
                setting(what),
                str(len(few)),
                *(points(knock_on(before[how], source[how, what])) for how in chosen),
                *(points(knock_on(before[how], source[how, twice])) for how in (one, often)),
                *(
                    f"£{mean(column(source[how, what], 'open_value')) / 1e6:.2f}bn"
                    for how in (one, often, last)
                ),
            )
        )
    header = ("Setting", "Days", "Failure: one by one", "Failure: every 2 minutes",
              "Failure: end of the day", "Both: one by one", "Both: every 2 minutes",
              "Open: one by one", "Open: every 2 minutes", "Open: end of the day")  # fmt: skip
    return grid(header, out)


def loss_table(found: Mapping[Arm, Days]) -> str:
    out = []
    for how in ways():
        days = found[how, FAILURE]
        sold = column(days, "sold")
        shown = [f"£{x / 100 * mean(sold) / 1e3:,.0f}m" for x in plan()["variations"]["falls"]]
        worst = f"£{plan()['variations']['falls'][-1] / 100 * max(sold) / 1e3:,.0f}m"
        lender = max(max(column(days, f"lender_{x}")) for x in (10, 20)) / 1e3
        loan = f"£{max(column(days, 'failed_loan')) / 1e3:,.0f}m"
        out.append((named(how), *shown, worst, loan if how.credit else "", f"£{lender:,.0f}m"))
    falls = plan()["variations"]["falls"]
    header = ("How trades settle", *(f"Prices fall {x}%" for x in falls),
              f"Worst day, {falls[-1]}%", "Largest loan to the failed dealer",
              "Most the central bank lost, prices down 20%")  # fmt: skip
    return grid(header, out)


def write(folder: Path) -> Path:
    found, varied = (by_arm(runner.read_rows(folder / x)) for x in ("days.csv", "checks.csv"))
    first, second, third = three_tests(found)
    one, often, _ = compared()
    spare = varied[backup(), stop()]
    same = {d: found[often, stop()][d] for d in spare}
    alone = {d: found[one, stop()][d] for d in spare}
    few = {d: found[one, CALM][d] for d in spare}
    tests = [
        ("1. Credit stops: cut in delay after it, every 2 minutes against one by one", span(first),
         fragile(first)),
        ("2. The largest dealer fails: knock-on damage, every 2 minutes with credit, points",
         points(second), spreads(second)),
        ("3. Both at once: knock-on damage, one by one less end of the day, points", points(third),
         dangerous(third)),
    ]  # fmt: skip
    days = found[one, CALM]
    out = [
        "# When something breaks, does fast settlement contain it or spread it?\n",
        "Generated by `python -m study.shocks_study report`. Do not edit.\n",
        "Brackets hold 95% intervals from resampling whole days, unless another level is given. "
        "Knock-on damage is the share of value between the others that is unsettled at the close, "
        "less the same share when nothing goes wrong. Points are hundredths of that value.\n",
        "## The three tests\n",
        f"{len(days)} days. Intervals at {pct(LEVEL)}.\n",
        grid(("Test", "Result", "Finding"), tests),
        "## Every way of settling\n",
        f"The shock strikes between {plan()['settings']['earliest'] // 3600} and "
        f"{plan()['settings']['latest'] // 3600} hours after the opening. Credit that stops does "
        "not come back, and lost trades are not replaced.\n",
        main_table(found),
        "## A backup\n",
        f"On {len(spare)} days, settling one by one and switching to batches every "
        f"{backup().every // 60} minutes when credit stops leaves {pct(mean(left(spare)), 2)} "
        f"unsettled, against {pct(mean(left(alone)), 2)} without the switch. Delay after the "
        f"strike is cut by {span(cut(alone, spare))}. Against batches all day the cut is "
        f"{span(cut(same, spare))}. If the largest dealer also fails, knock-on damage is "
        f"{points(knock_on(few, varied[backup(), both()]))} points.\n",
        "## When credit stops or gets dearer\n",
        terms_table(found, varied),
        "## When dealers fail\n",
        "Knock-on damage in points.\n",
        failure_table(found, varied),
        "## What the others could lose\n",
        "On what they had sold to the failed dealer and must now sell for less, averaged over all "
        "days, with no offsetting between bonds.\n",
        loss_table(found),
    ]  # fmt: skip
    path = folder / "summary.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.shocks_study")
    parser.add_argument("step", choices=("develop", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step == "verify":
        unaltered(RESULTS, plan())
        with shocks_lab(CHECK, args.processes) as lab:
            compare_tables(RESULTS, run_test(lab))
        shutil.rmtree(CHECK)  # so the next check starts afresh
        return
    steps = {"develop": (DEVELOPMENT, run_development), "test": (RESULTS, run_test)}
    if args.step in steps:
        folder, step = steps[args.step]
        with shocks_lab(runner.ROOT / "runs" / folder.name, args.processes) as lab:
            save_tables(folder, step(lab), source_hash(), {"plan": plan()})
    for folder in (DEVELOPMENT, RESULTS):
        if (folder / "days.csv").exists():
            print(write(folder).read_text())


if __name__ == "__main__":
    main()
