"""python -m study.reaction_study price | rules | nexus | test | verify | report

Runs the plan in docs/PLAN_BANK_REACTION.md, one step at a time.
"""

import argparse
import csv
import json
import os
import shutil
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from study import runner
from study.reaction import (
    GROUPS,
    LEVELS,
    TOLERANCE,
    Lab,
    Profile,
    Search,
    base,
    cells_at,
    costs,
    expected_value,
    plan,
    reserve_share,
    savings,
    source_hash,
)
from study.report import grid, mean, pct, span
from study.stats import conclusion, difference, reduction

SEARCH = runner.ROOT / "results" / "reaction-search"
TEST = runner.ROOT / "results" / "reaction"
CHECK = runner.ROOT / "runs" / "reaction-check"
LISTS = ("held", "waited", "unpaid", "due")
SINGLES = ("delay", "bank_tail", "passed_max", "decisions", "proven", "inputs", "journal")


@dataclass(frozen=True, slots=True)
class Settled:
    policy: str
    start: int
    price: float
    unpaid: float
    profile: Profile | None
    path: tuple[Profile, ...]
    unrest: float | None  # the most any one-level move saves

    @property
    def share(self) -> float:
        return reserve_share(self.profile) if self.profile else float("nan")


def record(name: str, found: Sequence[Settled], folder: Path = SEARCH) -> None:
    """Adds to `search.json`, replacing an earlier entry of the same name."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "search.json"
    everything = json.loads(path.read_text()) if path.exists() else {}
    everything[name] = [asdict(s) for s in found]
    path.write_text(json.dumps(everything, indent=1) + "\n")


def recorded(name: str, folder: Path = SEARCH) -> list[Settled]:
    entries = json.loads((folder / "search.json").read_text()).get(name, [])
    return [
        Settled(
            **{
                **e,
                "profile": tuple(e["profile"]) if e["profile"] else None,
                "path": tuple(map(tuple, e["path"])),
            }
        )
        for e in entries
    ]


def settle_both(search: Search, policy: str, price: float, unpaid: float = 0) -> list[Settled]:
    found = []
    for start in search.plan["starts"]:
        began = time.monotonic()
        o = search.settle(policy, start, price, unpaid)
        unrest = None
        if o.profile:
            at = savings(search.rows(policy, o.profile, search.days), o.profile, price, unpaid)
            unrest = float(max(max(options.values()) for options in at))
        found.append(Settled(policy, start, price, unpaid, o.profile, o.path, unrest))
        took = time.monotonic() - began
        print(f"{policy}, price {price}, start {start}: {o.profile}, {took:.0f} s", flush=True)
    return found


def set_price(search: Search) -> None:
    """Try every price in the plan under LSM+. The nearest to the target wins, lower on a tie."""
    found = [s for p in search.plan["prices"] for s in settle_both(search, "LSM+", p)]
    record("price", found)


def chosen_price() -> float:
    by_price: dict[float, list[float]] = {}
    for s in recorded("price"):
        by_price.setdefault(s.price, []).append(s.share)
    target = plan()["search"]["target_share"]
    return min(by_price, key=lambda p: (abs(mean(by_price[p]) - target), p))


def sensitivities() -> list[tuple[float, float]]:
    """Price and days added for an unpaid payment."""
    price = chosen_price()
    return [(price / 2, 0), (price * 2, 0), (price, 1)]


def settle_policy(search: Search, policy: str, *, also: bool) -> None:
    record(policy, settle_both(search, policy, chosen_price()))
    if also:
        found = [s for p, extra in sensitivities() for s in settle_both(search, policy, p, extra)]
        record(f"{policy}, sensitivity", found)


def policies() -> tuple[str, str, str]:
    return "LSM+", str(plan()["simple_rule"]), "NEXUS"


def frozen() -> dict[str, list[Profile]]:
    """The settled levels committed to the plan file before any test day is run."""
    test = plan()["test"]
    if "settled" not in test:
        raise SystemExit("no levels have been frozen yet")
    return {p: [tuple(x) for x in test["settled"][p]] for p in policies()}


# The test


def test_rows(lab: Lab) -> list[dict[str, Any]]:
    """One row per day, policy, settled outcome and one-bank move. Only the row without a move
    lists every bank. The others list the bank that moved.
    """
    test, seed = plan()["test"], base().seed
    days = range(test["first_day"], test["first_day"] + test["days"])
    wanted = [(p, x, d) for p, outcomes in frozen().items() for x in outcomes for d in days]
    lab.run(c for p, x, d in wanted for c in cells_at(p, seed, d, x))
    out = []
    for policy, profile, day in wanted:
        cells = cells_at(policy, seed, day, profile)
        for cell, row in zip(cells, lab.run(cells), strict=True):
            moved = [b for b in range(20) if cell.levels[b] != cells[0].levels[b]]
            level = f"{cell.levels[moved[0]]:g}" if moved else ""
            out.append(line(policy, profile, day, row, moved, level))
    return out


def line(
    policy: str,
    profile: Profile,
    day: int,
    row: Mapping[str, Any],
    moved: Sequence[int] = (),
    level: str = "",
) -> dict[str, Any]:
    """One row of `days.csv`."""
    return {
        "policy": policy,
        "profile": " ".join(map(str, profile)),
        "day": day,
        "mover": moved[0] if moved else "",
        "level": level,
        **{name: " ".join(str(row[name][b]) for b in (moved or range(20))) for name in LISTS},
        **{name: row[name] for name in SINGLES},
    }


def save_test(rows: Sequence[Mapping[str, Any]]) -> None:
    TEST.mkdir(parents=True, exist_ok=True)
    with (TEST / "days.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    manifest = {
        "source_sha256": source_hash(),
        "environment": runner.environment(),
        "plan": plan(),
        "price": chosen_price(),
        "outputs": {"days.csv": runner.file_hash(TEST / "days.csv")},
    }
    (TEST / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


def verify(processes: int) -> None:
    """Run every test day again from scratch and compare every value."""
    manifest = json.loads((TEST / "manifest.json").read_text())
    if runner.file_hash(TEST / "days.csv") != manifest["outputs"]["days.csv"]:
        raise SystemExit("days.csv is not the file the manifest describes")
    if manifest["plan"] != plan():
        raise SystemExit("the plan file has changed since the test")
    saved = runner.read_rows(TEST / "days.csv")
    with Lab(CHECK, processes) as lab:
        again = [runner.as_text(r) for r in test_rows(lab)]
    wrong = sum(a != b for a, b in zip(again, saved, strict=True))
    if wrong:
        raise SystemExit(f"{wrong} of {len(saved)} rows differ")
    shutil.rmtree(CHECK)  # so the next check starts afresh
    print(f"{len(saved)} rows reproduced exactly, journals included")


# The report

type Rows = list[dict[str, Any]]


def read_test(folder: Path | None = None) -> dict[tuple[str, Profile], dict[int, Rows]]:
    """By policy and outcome, then day: the rows in the order of `cells_at`."""
    found: dict[tuple[str, Profile], dict[int, Rows]] = {}
    for r in runner.read_rows((folder or TEST) / "days.csv"):
        profile = tuple(int(k) for k in r["profile"].split())
        row: dict[str, Any] = dict(r)
        for name in LISTS:
            values = [int(x) for x in r[name].split()]
            if r["mover"]:
                full = [0] * 20
                full[int(r["mover"])] = values[0]
                values = full
            row[name] = values
        found.setdefault((r["policy"], profile), {}).setdefault(int(r["day"]), []).append(row)
    return found


def levels_text(profile: Profile) -> str:
    return " / ".join(f"{LEVELS[k]:g}%" for k in profile)


def daily(days: Mapping[int, Rows], what: str, price: float = 0) -> list[float]:
    """One figure a day with every bank at its settled level."""
    s = base()
    size = expected_value(s).sum()
    rows = [days[d][0] for d in sorted(days)]
    if what == "cost":
        return [float(costs(r, price, s.day_seconds).sum() / size) for r in rows]
    return [float(r[what]) for r in rows]


def write_test() -> Path:
    price = json.loads((TEST / "manifest.json").read_text())["price"]
    data = read_test()
    unrest = {
        key: max(max(options.values()) for options in savings(days, key[1], price))
        for key, days in data.items()
    }
    calm = all(x <= TOLERANCE for x in unrest.values())
    settled = [
        "## Are the levels still settled?\n",
        f"The most one bank saves by moving one level alone. The limit is {pct(TOLERANCE, 0)}.\n",
        grid(
            ("Outcome", "Largest saving", "Settled"),
            [(outcome(k), pct(x, 2), "yes" if x <= TOLERANCE else "NO") for k, x in unrest.items()],
        ),
    ]
    path = TEST / "summary.md"
    path.write_text("\n".join(judged("study.reaction_study", data, price, calm, settled)))
    return path


def outcome(key: tuple[str, Profile]) -> str:
    return f"{key[0]} ({levels_text(key[1])})"


def judged(
    module: str,
    data: Mapping[tuple[str, Profile], Mapping[int, Rows]],
    price: float,
    calm: bool,
    settled: Sequence[str],
) -> list[str]:
    """The report on a test. `calm` says whether the levels passed their check, and `settled` is
    the section that shows it.
    """
    s = base()
    size = expected_value(s)
    lsm, rule, nexus = policies()
    names = {key: outcome(key) for key in data}
    inputs = [{d: rows[0]["due"] for d, rows in days.items()} for days in data.values()]
    if any(i != inputs[0] for i in inputs):
        raise ValueError("the policies did not face the same payments")
    out = [
        "# When banks choose their own reserves\n",
        f"Generated by `python -m {module} report`. Do not edit.\n",
        "Brackets hold 95% intervals from resampling whole days. A positive cut is an improvement. "
        "A positive tail change is worse for the worst banks. Costs are per unit of expected daily "
        "value, in days.\n",
        f"{len(inputs[0])} new base-case days. Price of reserves: {price:g}.\n",
        "## Settled outcomes\n",
        "Levels are for the 3 largest banks, the next 5 and the other 12.\n",
        grid(
            (
                "Policy",
                "Levels",
                "Total reserves",
                "Total cost",
                "of which reserves",
                "Delay D",
                "Bank tail",
                "Value settled",
                "Most times passed",
            ),
            [
                (
                    policy,
                    levels_text(profile),
                    f"{reserve_share(profile):.2f}%",
                    f"{mean(daily(days, 'cost', price)):.4f}",
                    f"{price * reserve_share(profile) / 100:.4f}",
                    f"{mean(daily(days, 'delay')):.4f}",
                    f"{mean(daily(days, 'bank_tail')):.4f}",
                    pct(
                        1
                        - sum(sum(r[0]["unpaid"]) for r in days.values())
                        / sum(sum(r[0]["due"]) for r in days.values())
                    ),
                    f"{max(daily(days, 'passed_max')):.0f}",
                )
                for (policy, profile), days in data.items()
            ],
        ),
        "## Comparisons\n",
        "The first group tests the hypothesis. The rest are descriptive.\n",
    ]
    verdicts = []
    for a, b in ((rule, nexus), (lsm, nexus), (lsm, rule)):
        rows: list[tuple[str, ...]] = []
        for ka in (k for k in data if k[0] == a):
            for kb in (k for k in data if k[0] == b):
                x, y = data[ka], data[kb]
                cost = reduction(daily(x, "cost", price), daily(y, "cost", price))
                delay = reduction(daily(x, "delay"), daily(y, "delay"))
                tail = difference(daily(x, "bank_tail"), daily(y, "bank_tail"))
                if (a, b) == (rule, nexus):
                    verdicts.append(conclusion(cost, tail))
                rows.append((names[ka], names[kb], span(cost), span(delay), span(tail, 2, "")))
        out.append(
            grid(("From", "To", "Cut in total cost", "Cut in delay", "Bank tail, points"), rows)
        )
    agreed = verdicts[0] if len(set(verdicts)) == 1 and calm else "Inconclusive"
    out.append(f"**{rule} → NEXUS under the decision rule: {agreed}.**\n")
    out.extend(settled)
    out.append("## Cost by size of bank\n")
    lines: list[tuple[str, ...]] = []
    for key, days in data.items():
        by_bank = np.mean([costs(r[0], price, s.day_seconds) for r in days.values()], axis=0)
        shares = [float(by_bank[list(g)].sum() / size[list(g)].sum()) for g in GROUPS]
        lines.append((names[key], *(f"{x:.4f}" for x in shares)))
    out.append(grid(("Outcome", "3 largest", "Next 5", "Other 12"), lines))
    for key, days in data.items():
        if all(rows[0]["proven"] for rows in days.values()):  # blank for policies without a solver
            share = sum(daily(days, "proven")) / sum(daily(days, "decisions"))
            out.append(f"{names[key]}: {pct(share)} of decisions proven optimal.\n")
    return out


def search_table(found: Sequence[Settled]) -> str:
    return grid(
        (
            "Policy",
            "Price",
            "Extra days if unpaid",
            "Start",
            "Settled levels",
            "Total reserves",
            "Most a bank saves by moving",
            "Levels tried on all days",
        ),
        [
            (
                s.policy,
                f"{s.price:g}",
                f"{s.unpaid:g}",
                f"{LEVELS[s.start]:g}%",
                levels_text(s.profile) if s.profile else "none",
                f"{s.share:.2f}%",
                "" if s.unrest is None else pct(s.unrest, 2),
                str(len(s.path)),
            )
            for s in found
        ],
    )


def write_search() -> Path:
    out = [
        "# The search for settled reserve levels\n",
        "Generated by `python -m study.reaction_study report`. Do not edit.\n",
        "Development days only. Levels are for the 3 largest banks, the next 5 and the other 12.\n",
    ]
    for name in json.loads((SEARCH / "search.json").read_text()):
        out.append(f"## {name.capitalize() if name == 'price' else name}\n")
        out.append(search_table(recorded(name)))
    out.append(f"**Price used: {chosen_price():g}.**\n")
    path = SEARCH / "summary.md"
    path.write_text("\n".join(out))
    return path


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m study.reaction_study")
    parser.add_argument(
        "step", choices=("price", "rules", "nexus", "nexus-also", "test", "verify", "report")
    )
    parser.add_argument("--processes", type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    lsm, rule, nexus = policies()
    if args.step in ("price", "rules", "nexus", "nexus-also"):
        with Lab(runner.ROOT / "runs" / "reaction-search", args.processes) as lab:
            search = Search(lab)
            if args.step == "price":
                set_price(search)
            elif args.step == "rules":
                for policy in (lsm, rule):
                    settle_policy(search, policy, also=True)
            else:
                settle_policy(search, nexus, also=args.step == "nexus-also")
    elif args.step == "test":
        with Lab(runner.ROOT / "runs" / "reaction", args.processes) as lab:
            save_test(test_rows(lab))
    elif args.step == "verify":
        verify(args.processes)
        return
    if (SEARCH / "search.json").exists():
        print(write_search().read_text())
    if (TEST / "days.csv").exists():
        print(write_test().read_text())


if __name__ == "__main__":
    main()
