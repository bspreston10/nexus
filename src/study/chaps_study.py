"""python -m study.chaps_study check | choose | test | verify | report

Runs the plan in docs/PLAN_REAL_DATA.md, one step at a time.
"""

import argparse
import json
import os
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from gaia.scenario import load
from study import runner
from study.chaps import Cell, Setting, chaps_lab, plan, settings, source_hash
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, compare, grid, mean, pct, ratio, span
from study.stats import conclusion

DEVELOPMENT = runner.ROOT / "results" / "chaps-development"
RESULTS = runner.ROOT / "results" / "chaps"
CHECK = runner.ROOT / "runs" / "chaps-check"
RULES = tuple(f"Swap, {method}" for method in runner.SWAP_METHODS)
COMPARATOR, SOLVER = "LSM+", "NEXUS"

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]
type Arms = dict[str, Days]


# Do the days look like the published figures?


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    published: str
    found: float
    low: float
    high: float
    show: Callable[[float], str]

    @property
    def passed(self) -> bool:
        return self.low <= self.found <= self.high


def checks(s: Setting, features: Sequence[Mapping[str, str]], lsm: Days) -> list[Check]:
    """The targets and ranges fixed in the plan. All days count, weighted by what was paid."""

    def total(name: str) -> float:
        return sum(float(f[name]) for f in features)

    def by_part(name: str) -> np.ndarray:
        parts = np.sum([[float(x) for x in f[name].split()] for f in features], axis=0)
        shares: np.ndarray = parts / parts.sum()
        return shares

    values = [float(f["value"]) for f in features]
    curve = 100 * np.cumsum(by_part("submitted"))
    gap = float(np.max(np.abs(curve - np.array(s.submitted))))
    minutes = wait(lsm)
    return [
        Check(
            "Payments of £1m or less",
            "94%",
            total("up_to_1m") / total("payments"),
            0.92,
            0.96,
            pct,
        ),
        Check(
            "Value in payments over £1m",
            "97%",
            total("value_over_1m") / total("value"),
            0.96,
            0.98,
            pct,
        ),
        Check(
            "Payments under £10,000",
            "56%",
            total("under_10k") / total("payments"),
            0.52,
            0.60,
            pct,
        ),
        Check(
            "Mean payment, £",
            f"{s.mean:,.0f}",
            total("value") / total("payments"),
            0.95 * s.mean,
            1.05 * s.mean,
            "{:,.0f}".format,
        ),
        Check(
            "Median payment, £",
            f"{s.median:,.0f}",
            mean([float(f["median"]) for f in features]),
            0.95 * s.median,
            1.05 * s.median,
            "{:,.0f}".format,
        ),
        Check(
            "Change in total value from day to day",
            "13.5%",
            float(np.std(values) / np.mean(values)),
            0.115,
            0.155,
            pct,
        ),
        Check("Largest gap from the submission curve, points", "0", gap, 0.0, 2.0, "{:.1f}".format),
        Check(
            "Four largest banks' share of value",
            "76% to 80%",
            float(np.sort(by_part("sent"))[-4:].sum()),
            0.74,
            0.82,
            pct,
        ),
        Check("Wait per £ under LSM+, minutes", "about 27", minutes, 10.0, 45.0, "{:.1f}".format),
    ]


def wait(days: Days) -> float:
    """Average minutes that a pound waits."""
    return sum(int(r["waited"]) for r in days.values()) / 60 / _sum(days, "due_value")


def _sum(days: Days, name: str) -> int:
    return sum(int(r[name]) for r in days.values())


def check_table(found: Sequence[Check]) -> str:
    return grid(
        ("Feature", "Published", "These days", "Accepted", "Passed"),
        [
            (
                c.name,
                c.published,
                c.show(c.found),
                f"{c.show(c.low)} to {c.show(c.high)}",
                "yes" if c.passed else "NO",
            )
            for c in found
        ],
    )


# Running


def main_setting() -> Setting:
    return settings()["main"]


def development_cells(policies: Sequence[str | None], days: int) -> list[Cell]:
    d = plan()["development"]
    return [
        Cell(main_setting(), d["seed"], d["first_day"] + k, p)
        for p in policies
        for k in range(days)
    ]


def rows(lab: Lab, cells: Iterable[Cell]) -> list[Row]:
    """Everything that a repeat must match, so not the key or the time taken."""
    return [{k: v for k, v in row.items() if k not in ("key", "slowest")} for row in lab.run(cells)]


def run_development(lab: Lab, choose: bool) -> None:
    """Checks the days. With `choose`, also tries the four rules, but only if every check passes."""
    d = plan()["development"]
    features = rows(lab, development_cells([None], d["days"]))
    arms = rows(lab, development_cells([COMPARATOR], d["days"]))
    if choose:
        found = checks(main_setting(), _texts(features), by_policy(_texts(arms))[COMPARATOR])
        if not all(c.passed for c in found):
            raise SystemExit("a check failed, so no policies are compared")
        arms += rows(lab, development_cells(RULES, d["choice_days"]))
    save_tables(DEVELOPMENT, (arms, features), source_hash(), {"plan": plan()})


def rule() -> str:
    """The version committed to the plan file before any test day is run."""
    chosen = plan()["test"].get("rule")
    if chosen not in RULES:
        raise SystemExit("no rule has been chosen yet")
    return str(chosen)


def test_seed() -> int:
    return load(runner.ROOT / "scenarios" / "base.toml").seed


def test_days(variant: str) -> range:
    t = plan()["test"]
    return range(t["first_day"], t["first_day"] + t["fewer_days"].get(variant, t["days"]))


def run_test(lab: Lab) -> tuple[list[Row], list[Row]]:
    """The policies' results, and the features of the days in the main setting."""
    seed, policies = test_seed(), (COMPARATOR, rule(), SOLVER)
    features = rows(lab, [Cell(main_setting(), seed, d) for d in test_days("main")])
    found = []
    for name, s in settings().items():
        found += rows(lab, [Cell(s, seed, d, p) for d in test_days(name) for p in policies])
        print(f"{name}: done", flush=True)
    return found, features


def slowest(lab: Lab) -> dict[str, dict[str, float]]:
    """The longest decision in seconds. It varies between runs, so it is kept apart."""
    found: dict[str, dict[str, float]] = {}
    for row in lab.done.values():
        if "slowest" in row:
            arms = found.setdefault(row["variant"], {})
            arms[row["policy"]] = max(arms.get(row["policy"], 0.0), row["slowest"])
    return found


def verify(processes: int) -> None:
    """Run the test again from scratch and compare every value."""
    unaltered(RESULTS, plan())
    with chaps_lab(CHECK, processes) as lab:
        compare_tables(RESULTS, run_test(lab))
    shutil.rmtree(CHECK)  # so the next check starts afresh


# Reporting


def _texts(found: Sequence[Row]) -> list[dict[str, str]]:
    return [runner.as_text(r) for r in found]


def by_policy(found: Iterable[dict[str, str]]) -> Arms:
    arms: Arms = {}
    for r in found:
        days = arms.setdefault(r["policy"], {})
        if int(r["day"]) in days:
            raise ValueError(f"day {r['day']} appears twice for {r['policy']}")
        days[int(r["day"])] = r
    return arms


def same_days(arms: Arms) -> Arms:
    """Stops unless every policy faced the same payments and opening balances."""
    inputs = [{d: r["inputs"] for d, r in days.items()} for days in arms.values()]
    if any(i != inputs[0] for i in inputs):
        raise ValueError("the policies did not face the same days")
    return arms


HEAD = "Generated by `python -m study.chaps_study report`. Do not edit.\n"


def write_development() -> Path:
    arms = by_policy(runner.read_rows(DEVELOPMENT / "days.csv"))
    features = runner.read_rows(DEVELOPMENT / "checks.csv")
    out = [
        "# Development days\n",
        HEAD,
        "## Do the days look real?\n",
        f"{len(features)} development days.\n",
        check_table(checks(main_setting(), features, arms[COMPARATOR])),
    ]
    tried = [p for p in RULES if p in arms]
    if tried:
        shared = {p: {d: arms[p][d] for d in arms[tried[0]]} for p in (COMPARATOR, *tried)}
        same_days(shared)
        best = min(tried, key=lambda p: mean(column(arms[p], "delay")))
        out += [
            "## Choosing the simple rule\n",
            f"{len(arms[best])} of those days. They choose the rule and are not results.\n",
            outcome_table(shared),
            f"**Lowest mean delay: {best}.**\n",
        ]
    path = DEVELOPMENT / "summary.md"
    path.write_text("\n".join(out))
    return path


def outcome_table(arms: Arms) -> str:
    return grid(
        ("Policy", "Delay D", "Bank tail", "Minutes waited per £", "Value settled"),
        [
            (
                name,
                f"{mean(column(days, 'delay')):.4f}",
                f"{mean(column(days, 'bank_tail')):.4f}",
                f"{wait(days):.1f}",
                pct(ratio(days, "settled_value", "due_value")),
            )
            for name, days in arms.items()
        ],
    )


def write_test() -> Path:
    data: dict[str, list[dict[str, str]]] = {}
    for r in runner.read_rows(RESULTS / "days.csv"):
        data.setdefault(r["variant"], []).append(r)
    table = {name: same_days(by_policy(found)) for name, found in data.items()}
    timing = json.loads((RESULTS / "timing.json").read_text())
    arms, simple = table["main"], rule()
    features = runner.read_rows(RESULTS / "checks.csv")
    verdict = conclusion(*compare(arms, simple, SOLVER))
    pairs = ((simple, SOLVER), (COMPARATOR, simple), (COMPARATOR, SOLVER))
    out = [
        "# NEXUS on days built from published CHAPS figures\n",
        HEAD,
        "Brackets hold 95% intervals from resampling whole days. A positive cut is an improvement. "
        "A positive tail change is worse for the worst banks.\n",
        "## Main setting\n",
        f"{len(arms[simple])} new days.\n",
        outcome_table(arms),
        grid(
            ("Comparison", "Cut in delay", "Change in bank tail, points"),
            [
                (f"{a} → {b}", span(cut), span(tail, 2, ""))
                for a, b in pairs
                for cut, tail in [compare(arms, a, b)]
            ],
        ),
        f"**{simple} → {SOLVER} under the decision rule: {verdict}.**\n",
        "## One change at a time\n",
        "These cannot change the verdict. The last column applies the same rule to each.\n",
        grid(
            (
                "Setting",
                "Days",
                f"Cut, {COMPARATOR} → {SOLVER}",
                f"Cut, {simple} → {SOLVER}",
                "Bank tail, points",
                "Minutes per £, rule",
                "Value settled, rule",
                "Would conclude",
            ),
            [
                (
                    name,
                    str(len(a[simple])),
                    span(compare(a, COMPARATOR, SOLVER)[0]),
                    span(cut),
                    span(tail, 2, ""),
                    f"{wait(a[simple]):.1f}",
                    pct(ratio(a[simple], "settled_value", "due_value")),
                    conclusion(cut, tail),
                )
                for name, a in table.items()
                for cut, tail in [compare(a, simple, SOLVER)]
            ],
        ),
        "## Giant payments\n",
        "Payments larger than everything their sender holds at the start of the day.\n",
        grid(
            ("Setting", "A day", "Share of value", *(f"Share of delay, {p}" for p in arms)),
            [
                (
                    name,
                    f"{mean(column(a[simple], 'giants')):.0f}",
                    pct(ratio(a[simple], "giant_value", "due_value")),
                    *(pct(ratio(a[p], "giant_waited", "waited")) for p in arms),
                )
                for name, a in table.items()
            ],
        ),
        "## The solver\n",
        grid(
            ("Setting", "Decisions proven best", "Slowest decision, s"),
            [
                (
                    name,
                    pct(ratio(a[SOLVER], "proven", "decisions")),
                    f"{timing[name][SOLVER]:.1f}",
                )
                for name, a in table.items()
            ],
        ),
        "## Do the test days look real?\n",
        check_table(checks(main_setting(), features, arms[COMPARATOR])),
    ]
    path = RESULTS / "summary.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.chaps_study")
    parser.add_argument("step", choices=("check", "choose", "test", "verify", "report"))
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step in ("check", "choose"):
        with chaps_lab(runner.ROOT / "runs" / "chaps-development", args.processes) as lab:
            run_development(lab, args.step == "choose")
    elif args.step == "test":
        with chaps_lab(runner.ROOT / "runs" / "chaps", args.processes) as lab:
            save_tables(RESULTS, run_test(lab), source_hash(), {"plan": plan()})
            (RESULTS / "timing.json").write_text(json.dumps(slowest(lab), indent=1) + "\n")
    elif args.step == "verify":
        verify(args.processes)
        return
    if args.step != "test" and (DEVELOPMENT / "days.csv").exists():
        print(write_development().read_text())
    if (RESULTS / "days.csv").exists():
        print(write_test().read_text())


if __name__ == "__main__":
    main()
