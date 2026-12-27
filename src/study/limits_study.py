"""python -m study.limits_study develop | limits | mix | verify-limits | verify-mix | report

Runs the plan in docs/PLAN_WHAT_LIMITS.md, one step at a time. "limits" is its parts A and B, and
"mix" its parts C and D.
"""

import argparse
import itertools
import math
import os
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from study import chaps, runner
from study.chaps_study import RULES, Check, by_policy, check_table, checks, same_days, test_seed
from study.limits import FEATURES, Cell, limits_lab, plan, source_hash
from study.reaction import Lab
from study.reaction_retest import compare_tables, save_tables, unaltered
from study.report import column, grid, mean, pct, ratio, span
from study.stats import (
    GUARDRAIL,
    MATERIAL,
    RESAMPLES,
    Interval,
    conclusion,
    difference,
    reduction,
    share_closed,
)

DEVELOPMENT = runner.ROOT / "results" / "limits-development"
LIMITS = runner.ROOT / "results" / "limits"
MIX = runner.ROOT / "results" / "limits-mix"
CHECK = runner.ROOT / "runs" / "limits-check"
SOLVER, COMPARATOR = "NEXUS", "LSM+"
KINDS = ("simple", "chaps")
MIXTURES = tuple("".join(x) for x in itertools.product("01", repeat=len(FEATURES)))
LEVEL = 1 - 0.05 / 3  # three tests share one chance in twenty of a false finding
SHARE_MATERIAL = 0.025  # a feature matters if it moves the cut by more than 2.5 points

type Row = dict[str, Any]
type Days = dict[int, dict[str, str]]
type Arms = dict[str, Days]


# Running


def rows(lab: Lab, cells: Iterable[Cell]) -> list[Row]:
    """Everything that a repeat must match, so not the key or the time taken. All have one shape."""
    found = [{k: v for k, v in r.items() if k not in ("key", "slowest")} for r in lab.run(cells)]
    names = list(dict.fromkeys(name for r in found for name in r))
    return [{name: r.get(name) for name in names} for r in found]


def rule() -> str:
    """The version committed to the plan file before any test day is run."""
    chosen = plan().get("test", {}).get("rule")
    if chosen not in RULES:
        raise SystemExit("no rule has been chosen yet")
    return str(chosen)


def ladder(kind: str, seed: int, days: Sequence[int], simple: str, slow_days: int) -> list[Cell]:
    """Part B's arms for one kind of day. Small pieces are slow for the solver, so it has fewer."""
    p = plan()
    sizes = p["splitting"]["thresholds"]
    arms: list[tuple[str, int, float]] = [(a, 0, 1.0) for a in (COMPARATOR, simple, SOLVER)]
    arms += [(simple, size, 1.0) for size in sizes]
    arms += [(SOLVER, size, 1.0) for size in sizes if size >= sizes[0]]
    arms += [(a, 0, 1.0) for a in ("one at a time", "lowest", "lowest, placed")]
    arms += [(simple, 0, extra) for extra in p["splitting"]["extra_reserves"]]
    cells = [Cell(kind, seed, d, a, size, extra) for a, size, extra in arms for d in days]
    small = [size for size in sizes if size < sizes[0]]
    return cells + [Cell(kind, seed, d, SOLVER, size) for size in small for d in days[:slow_days]]


def development_days(name: str) -> range:
    d = plan()["development"]
    return range(d["first_day"], d["first_day"] + d[name])


def run_development(lab: Lab) -> None:
    """Checks the days, chooses the simple rule, then measures how much results vary."""
    seed = plan()["development"]["seed"]
    days, choice, trial = (development_days(n) for n in ("days", "choice_days", "trial_days"))
    features = rows(lab, [Cell(k, seed, d, "describe") for k in KINDS for d in days])
    cells = [Cell("chaps", seed, d, COMPARATOR) for d in days]
    cells += [Cell("chaps", seed, d, r) for r in RULES for d in choice]
    first = rows(lab, cells)
    best = best_rule(by_policy(_texts(_renamed(first[len(days) :]))))
    print(f"lowest mean delay: {best}", flush=True)
    done = set(cells)
    more = [c for k in KINDS for c in ladder(k, seed, trial, best, 0) if c not in done]
    ends = [Cell(k, seed, d, a) for k in (MIXTURES[0], MIXTURES[-1]) for a in (best, SOLVER)
            for d in choice]  # fmt: skip
    save_tables(DEVELOPMENT, (rows(lab, cells + more + ends), features), source_hash(),
                {"plan": plan()})  # fmt: skip


def best_rule(arms: Arms) -> str:
    return min(RULES, key=lambda r: mean(column(arms[r], "delay")))


def _renamed(found: Sequence[Row]) -> list[Row]:
    return [r | {"policy": r["arm"]} for r in found]


def run_limits(lab: Lab) -> tuple[list[Row], list[Row]]:
    t, seed = plan()["test"], test_seed()
    days = range(t["first_day"], t["first_day"] + t["days"])
    cells = [c for k in KINDS for c in ladder(k, seed, days, rule(), t["slow_days"])]
    features = [Cell(k, seed, d, "describe") for k in KINDS for d in days]
    return rows(lab, cells), rows(lab, features)


def map_kinds() -> list[str]:
    m = plan()["map"]
    return [f"map {r} {o}" for r in m["reserves"] for o in m["net_owed"]]


def run_mix(lab: Lab) -> tuple[list[Row], list[Row]]:
    t, seed = plan()["test"], test_seed()
    first = t["mix_first_day"]
    days, fewer = range(first, first + t["mix_days"]), range(first, first + t["map_days"])
    cells = [Cell(k, seed, d, a) for k in MIXTURES for a in (rule(), SOLVER) for d in days]
    cells += [
        Cell(k, seed, d, a) for k in map_kinds() for a in (rule(), SOLVER, "lowest") for d in fewer
    ]
    features = [Cell(k, seed, d, "describe") for k in MIXTURES for d in days]
    features += [Cell(k, seed, d, "describe") for k in map_kinds() for d in fewer]
    return rows(lab, cells), rows(lab, features)


# Working out


def shapley_weights(features: int) -> np.ndarray:
    """`weights @ values` gives each feature's share, with values in the order of `MIXTURES`.

    A share is what changing that feature does, averaged over every order of changing them all.
    """
    weights = np.zeros((features, 2**features))
    for at, levels in enumerate(itertools.product((0, 1), repeat=features)):
        before = sum(levels)
        for j, on in enumerate(levels):
            size = before - on  # how many others are changed
            chance = math.factorial(size) * math.factorial(features - size - 1)
            weights[j, at] = (1 if on else -1) * chance / math.factorial(features)
    return weights


@dataclass(frozen=True, slots=True)
class Shares:
    each: tuple[Interval, ...]  # in the order of FEATURES, widened together
    total: Interval  # the whole change in the cut
    start: Interval  # the cut on all-simple days
    end: Interval  # the cut on days CHAPS-like in everything


def shares(baseline: np.ndarray, policy: np.ndarray, level: float = LEVEL) -> Shares:
    """Both hold a delay for each mixture (row) and day (column). Days are resampled whole."""
    weights = shapley_weights(round(math.log2(len(baseline))))
    days = baseline.shape[1]
    # How often each resample (row) uses each day (column).
    uses = np.random.default_rng(0).multinomial(days, [1 / days] * days, size=RESAMPLES)
    cut = 1 - policy.mean(axis=1) / baseline.mean(axis=1)
    again = 1 - (policy @ uses.T) / (baseline @ uses.T)
    found, spread = weights @ cut, weights @ again
    error = spread.std(axis=1)
    # One multiple of the errors that covers every share at once in `level` of the resamples.
    reach = np.abs(spread - found[:, None]) / np.where(error > 0, error, 1.0)[:, None]
    widest = float(np.quantile(reach.max(axis=0), level))

    def plain(estimate: float, resampled: np.ndarray) -> Interval:
        low, high = np.quantile(resampled, (0.025, 0.975))
        return Interval(float(estimate), float(low), float(high))

    return Shares(
        tuple(
            Interval(float(f), float(f - widest * e), float(f + widest * e))
            for f, e in zip(found, error, strict=True)
        ),
        plain(cut[-1] - cut[0], again[-1] - again[0]),
        plain(cut[0], again[0]),
        plain(cut[-1], again[-1]),
    )


def share_verdict(i: Interval) -> str:
    if i.low > SHARE_MATERIAL or i.high < -SHARE_MATERIAL:
        return "Material"
    if i.low >= -SHARE_MATERIAL and i.high <= SHARE_MATERIAL:
        return "Not material"
    return "Not shown either way"


def pair_effects(cut: np.ndarray) -> list[tuple[str, str, float]]:
    """How much more two features do together than apart, averaged over the other four."""
    at = {levels: k for k, levels in enumerate(MIXTURES)}
    found = []
    for i, j in itertools.combinations(range(len(FEATURES)), 2):
        joint = []
        for levels in MIXTURES:
            if levels[i] == levels[j] == "0":
                one, two = _on(levels, i), _on(levels, j)
                both = _on(one, j)
                joint.append(cut[at[both]] - cut[at[one]] - cut[at[two]] + cut[at[levels]])
        found.append((FEATURES[i], FEATURES[j], float(np.mean(joint))))
    return sorted(found, key=lambda x: -abs(x[2]))


def _on(levels: str, place: int) -> str:
    return levels[:place] + "1" + levels[place + 1 :]


def reserves_needed(target: float, by_multiple: Mapping[float, float]) -> float | None:
    """The multiple of its reserves at which the simple rule's mean delay falls to the target,
    reading straight lines between the multiples tried. None if none of them reaches it.
    """
    points = sorted(by_multiple.items())
    if points[0][1] <= target:
        return points[0][0]
    for (a, before), (b, after) in itertools.pairwise(points):
        if after <= target:
            return a + (b - a) * (before - target) / (before - after)
    return None


# Reporting


HEAD = "Generated by `python -m study.limits_study report`. Do not edit.\n"
LOWEST = {
    "one at a time": "Best batch at each decision, payments split at will",
    "lowest": "Lowest possible, payments split at will",
    "lowest, placed": "Lowest possible, and reserves placed ideally",
}


def _texts(found: Sequence[Row]) -> list[dict[str, str]]:
    return [runner.as_text(r) for r in found]


def by_kind(found: Iterable[dict[str, str]]) -> dict[str, Arms]:
    """kind -> arm -> day -> row. An arm's name says what was done to the day."""
    kinds: dict[str, list[dict[str, str]]] = {}
    for r in found:
        kinds.setdefault(r["kind"], []).append(r | {"policy": arm_name(r)})
    return {kind: by_policy(given) for kind, given in kinds.items()}


def arm_name(r: Mapping[str, str]) -> str:
    split = f", split at £{r['split']}m" if int(r["split"]) else ""
    extra = f", reserves x {r['extra']}" if float(r["extra"]) != 1 else ""
    return r["arm"] + split + extra


def on_shared_days(a: Days, b: Days) -> tuple[Days, Days]:
    both = a.keys() & b.keys()
    kept = tuple({d: r for d, r in days.items() if d in both} for days in (a, b))
    same_days({"a": kept[0], "b": kept[1]})
    return kept[0], kept[1]


def cut(a: Days, b: Days, level: float = 0.95) -> Interval:
    a, b = on_shared_days(a, b)
    return reduction(column(a, "delay"), column(b, "delay"), level)


def tail(a: Days, b: Days, level: float = 0.95) -> Interval:
    a, b = on_shared_days(a, b)
    return difference(column(a, "bank_tail"), column(b, "bank_tail"), level)


def minutes(days: Days) -> float:
    return sum(int(r["waited"]) for r in days.values()) / 60 / sum(column(days, "due_value"))


def splitting_verdict(delay: Interval, worst: Interval) -> str:
    if delay.low > MATERIAL:
        return (
            "Splitting helps, even with offsetting"
            if worst.high <= GUARDRAIL
            else "Splitting cuts delay, but the bank-tail guardrail failed"
        )
    if delay.low >= -MATERIAL and delay.high <= MATERIAL:
        return "Splitting makes no material difference"
    return "Inconclusive"


def of_value(days: Days, name: str) -> str:
    return pct(ratio(days, name, "simulated_value"))


def day_table(features: Sequence[dict[str, str]]) -> str:
    kinds: dict[str, Days] = {}
    for r in features:
        kinds.setdefault(r["kind"], {})[int(r["day"])] = r
    return grid(
        ("Kind of day", "Days", "Payments", "Reserves", "Net payers owe", "Cannot be funded"),
        [
            (
                kind,
                str(len(days)),
                f"{mean(column(days, 'simulated')):,.0f}",
                *(of_value(days, name) for name in ("held", "owed", "unfunded")),
            )
            for kind, days in kinds.items()
        ],
    )


def tail_checks(features: Sequence[dict[str, str]]) -> list[Check]:
    """The corrected tail against real CHAPS payments, as shares of all value, small ones too."""
    chosen = [r for r in features if r["kind"] == "chaps"]
    value = sum(int(r["value"]) for r in chosen)
    return [
        Check(
            f"Value in payments over £{size}m",
            pct(share),
            sum(int(r[f"over_{size}m"]) for r in chosen) / value,
            share - 0.05,
            share + 0.05,
            pct,
        )
        for size, share in zip((100, 250, 500), plan()["tail_shares"], strict=True)
    ]


def ladder_table(arms: Arms, simple: str) -> str:
    named = [a for a in arms if "reserves x" not in a]
    out = []
    for name in named:
        days = arms[name]
        policy = name not in LOWEST
        out.append(
            (
                LOWEST.get(name, name),
                str(len(days)),
                f"{mean(column(days, 'delay')):.4f}",
                f"{minutes(days):.1f}" if policy else "",
                pct(ratio(days, "settled_value", "due_value")) if policy else "",
                span(cut(arms[simple], days)) if name != simple else "",
                span(tail(arms[simple], days), 2, "") if policy and name != simple else "",
            )
        )
    header = ("Policy", "Days", "Delay D", "Minutes per £", "Value settled")
    return grid((*header, f"Cut against {simple}", "Bank tail, points"), out)


def reserves_table(arms: Arms, simple: str) -> str:
    tried = {1.0: mean(column(arms[simple], "delay"))}
    for extra in plan()["splitting"]["extra_reserves"]:
        tried[extra] = mean(column(arms[f"{simple}, reserves x {extra}"], "delay"))
    main = plan()["splitting"]["thresholds"][0]
    out = []
    for name in (SOLVER, f"{simple}, split at £{main}m", f"{SOLVER}, split at £{main}m"):
        needed = reserves_needed(mean(column(arms[name], "delay")), tried)
        out.append((name, f"over {max(tried)} times" if needed is None else f"{needed - 1:+.0%}"))
    return grid(("To match", f"Extra reserves {simple} would need"), out)


def room(arms: Arms, simple: str, name: str) -> Interval:
    """How much of the gap from the simple rule to the lowest possible delay is closed."""
    return share_closed(*(column(arms[a], "delay") for a in (simple, name, "lowest")))


def write_limits(folder: Path, simple: str, days: range | None = None) -> Path:
    """Uses only the given days, if any are given. Development ran some policies on more."""
    found = runner.read_rows(folder / "days.csv")
    kinds = by_kind(r for r in found if days is None or int(r["day"]) in days)
    features = runner.read_rows(folder / "checks.csv")
    main = plan()["splitting"]["thresholds"][0]
    pieces = f"{simple}, split at £{main}m"
    out = [
        "# What limits settlement\n",
        HEAD,
        "Brackets hold 95% intervals from resampling whole days, unless another level is given. A "
        "positive cut is an improvement. A positive tail change is worse for the worst banks. On "
        "simple days, pieces are as large against the mean payment as on CHAPS-like days.\n",
        "## The days\n",
        "Shares of the value simulated. What cannot be funded must stay unpaid under any policy.\n",
        day_table([r for r in features if r["kind"] in KINDS]),
        check_table(tail_checks(features)),
    ]
    names = {"simple": "Simple days", "chaps": "CHAPS-like days, corrected"}
    for kind in KINDS:
        arms = kinds[kind]
        out += [f"## {names[kind]}\n", ladder_table(arms, simple)]
        closed = [(a, span(room(arms, simple, a))) for a in (SOLVER, pieces)]
        out += [grid(("Policy", "Share of the gap to the lowest possible delay closed"), closed)]
        out += [reserves_table(arms, simple)]
    arms = kinds["chaps"]
    delay, worst = (f(arms[simple], arms[SOLVER], LEVEL) for f in (cut, tail))
    split, split_worst = (f(arms[simple], arms[pieces], LEVEL) for f in (cut, tail))
    out += [
        "## Tests 1 and 2, on corrected CHAPS-like days\n",
        f"Intervals at {pct(LEVEL)}.\n",
        grid(
            ("Test", "Cut in delay", "Bank tail, points", "Finding"),
            [
                ("1. NEXUS", span(delay), span(worst, 2, ""), conclusion(delay, worst)),
                (
                    f"2. Splitting at £{main}m",
                    span(split),
                    span(split_worst, 2, ""),
                    splitting_verdict(split, split_worst),
                ),
            ],
        ),
    ]
    path = folder / "summary.md"
    path.write_text("\n".join(out))
    return path


def write_development() -> Path:
    found = runner.read_rows(DEVELOPMENT / "days.csv")
    arms = by_kind(found)
    best = best_rule(arms["chaps"])
    first, last = (arms[k] for k in (MIXTURES[0], MIXTURES[-1]))
    path = write_limits(DEVELOPMENT, best, development_days("trial_days"))
    text = path.read_text().replace("# What limits settlement\n", "# Development days\n", 1)
    text = text.split("## Tests 1 and 2")[0]
    choice = {r: arms["chaps"][r] for r in RULES}
    shared = set.intersection(*(set(days) for days in choice.values()))
    described = runner.read_rows(DEVELOPMENT / "checks.csv")
    features = [r for r in described if r["kind"] == "chaps"]
    text += "\n".join(
        [
            "## Phase 9's other checks\n",
            "The first and last were expected to fail, and are reported only (see the plan).\n",
            check_table(checks(chaps.settings()["main"], features, arms["chaps"][COMPARATOR])),
            "## Choosing the simple rule\n",
            f"The first {len(shared)} days.\n",
            grid(
                ("Rule", "Delay D"),
                [
                    (r, f"{mean([float(days[d]['delay']) for d in shared]):.4f}")
                    for r, days in choice.items()
                ],
            ),
            f"**Lowest mean delay: {best}.**\n",
            "## Do mixed days match the originals?\n",
            grid(
                ("Days", "Delay D, rule", "Cut, rule → NEXUS"),
                [
                    (name, f"{mean(column(a[best], 'delay')):.4f}", span(cut(a[best], a[SOLVER])))
                    for name, a in (
                        ("Simple", arms["simple"]),
                        ("Mixed, every feature simple", first),
                        ("CHAPS-like", arms["chaps"]),
                        ("Mixed, every feature CHAPS-like", last),
                    )
                ],
            ),
        ]
    )
    path.write_text(text)
    return path


def delays(kinds: Mapping[str, Arms], arm: str, names: Sequence[str]) -> np.ndarray:
    return np.array([column(kinds[k][arm], "delay") for k in names])


def write_mix() -> Path:
    kinds = by_kind(runner.read_rows(MIX / "days.csv"))
    for arms in kinds.values():
        same_days(arms)
    simple = rule()
    baseline, policy = (delays(kinds, a, MIXTURES) for a in (simple, SOLVER))
    s = shares(baseline, policy)
    cuts = 1 - policy.mean(axis=1) / baseline.mean(axis=1)
    m = plan()["map"]
    features = runner.read_rows(MIX / "checks.csv")
    owed: dict[str, Days] = {}
    for r in features:
        owed.setdefault(r["kind"], {})[int(r["day"])] = r

    def across(show: Any) -> str:  # noqa: ANN401
        return grid(
            ("Reserves", *(f"Net payers owe up to {pct(o)}" for o in m["net_owed"])),
            [
                (pct(r, 0), *(show(kinds[f"map {r} {o}"]) for o in m["net_owed"]))
                for r in m["reserves"]
            ],
        )

    out = [
        "# What removes NEXUS's gain\n",
        HEAD,
        f"The cut in delay from {simple} to NEXUS, on {baseline.shape[1]} days in each of "
        f"{len(MIXTURES)} mixtures of simple and CHAPS-like features.\n",
        "## Test 3: each feature's share\n",
        f"The six intervals hold together at {pct(LEVEL)}. The others are 95%. All in points.\n",
        grid(
            ("Feature made CHAPS-like", "Change in the cut", "Finding"),
            [
                *(
                    (name, span(i, 1, ""), share_verdict(i))
                    for name, i in zip(FEATURES, s.each, strict=True)
                ),
                ("**All six**", span(s.total, 1, ""), ""),
            ],
        ),
        f"The cut is {span(s.start)} with every feature simple and {span(s.end)} with every "
        "feature CHAPS-like.\n",
        "## Pairs\n",
        "How much more two features do together than apart, in points, averaged over the other "
        "four. Largest first. Descriptive.\n",
        grid(
            ("Pair", "Points"),
            [(f"{a} and {b}", f"{100 * x:+.1f}") for a, b, x in pair_effects(cuts)[:6]],
        ),
        "## Every mixture\n",
        "1 marks a feature that is CHAPS-like.\n",
        grid(
            (*FEATURES, "Delay D, rule", "Delay D, NEXUS", "Cut", "Decisions proven best"),
            [
                (
                    *levels,
                    f"{b:.4f}",
                    f"{p:.4f}",
                    pct(c),
                    pct(ratio(kinds[levels][SOLVER], "proven", "decisions")),
                )
                for levels, b, p, c in zip(
                    MIXTURES, baseline.mean(axis=1), policy.mean(axis=1), cuts, strict=True
                )
            ],
        ),
        "## Map: the cut from the rule to NEXUS\n",
        f"{len(kinds[map_kinds()[0]][simple])} days each, CHAPS-like in everything else. "
        "Reserves are a share of the value simulated.\n",
        across(lambda a: span(cut(a[simple], a[SOLVER]))),
        "## Map: the most any policy could cut the rule's delay\n",
        across(lambda a: span(cut(a[simple], a["lowest"]))),
        "## Map: delay under the rule\n",
        across(lambda a: f"{mean(column(a[simple], 'delay')):.3f}"),
        "## Map: value that cannot be funded\n",
        grid(
            ("Reserves", *(f"Net payers owe up to {pct(o)}" for o in m["net_owed"])),
            [
                (
                    pct(r, 0),
                    *(of_value(owed[f"map {r} {o}"], "unfunded") for o in m["net_owed"]),
                )
                for r in m["reserves"]
            ],
        ),
    ]
    path = MIX / "summary.md"
    path.write_text("\n".join(out))
    return path


STEPS = {"limits": (LIMITS, run_limits), "mix": (MIX, run_mix)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.limits_study")
    steps = ("develop", *STEPS, *(f"verify-{s}" for s in STEPS), "report")
    parser.add_argument("step", choices=steps)
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if args.step == "develop":
        with limits_lab(runner.ROOT / "runs" / "limits-development", args.processes) as lab:
            run_development(lab)
    elif args.step in STEPS:
        folder, run = STEPS[args.step]
        with limits_lab(runner.ROOT / "runs" / folder.name, args.processes) as lab:
            save_tables(folder, run(lab), source_hash(), {"plan": plan()})
    elif args.step != "report":
        folder, run = STEPS[args.step.removeprefix("verify-")]
        unaltered(folder, plan())
        with limits_lab(CHECK, args.processes) as lab:
            compare_tables(folder, run(lab))
        shutil.rmtree(CHECK)  # so the next check starts afresh
        return
    if (DEVELOPMENT / "days.csv").exists():
        print(write_development().read_text())
    if (LIMITS / "days.csv").exists():
        print(write_limits(LIMITS, rule()).read_text())
    if (MIX / "days.csv").exists():
        print(write_mix().read_text())


if __name__ == "__main__":
    main()
