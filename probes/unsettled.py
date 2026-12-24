"""Looks closer at the bank-reaction test, after its result was known. Not part of the verdict.

1. How sure is each one-bank saving on the test days?
2. How far is each settled outcome from the cheapest levels tried, for all banks together?
   This uses development days. Missing runs are repeated, which for NEXUS takes hours.

    python probes/unsettled.py
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from study import runner
from study.reaction import (
    GROUPS,
    Lab,
    Profile,
    Search,
    base,
    cells_at,
    costs,
    expected_value,
    mover,
    moves,
)
from study.reaction_study import SEARCH, chosen_price, frozen, levels_text, policies, read_test
from study.stats import reduction


def each_move(price: float) -> None:
    s = base()
    size = expected_value(s)
    names = ("largest", "next 5", "other 12")
    print("One-bank moves on the test days: saving and 95% interval")
    for (policy, profile), days in read_test().items():
        for n, m in enumerate(moves(profile), 1):

            def cost(day: int, row: Mapping[str, Any], group: int = m.group) -> float:
                bank = mover(group, day)
                return float(costs(row, price, s.day_seconds)[bank] / size[bank])

            x = reduction(
                [cost(d, rows[0]) for d, rows in days.items()],
                [cost(d, rows[n]) for d, rows in days.items()],
            )
            way = "more" if m.step > 0 else "less"
            print(
                f"{policy} ({levels_text(profile)}), {names[m.group]} hold {way}: "
                f"{x.estimate:+.2%} ({x.low:+.2%} to {x.high:+.2%})"
            )


def cheapest(price: float) -> None:
    s = base()
    size = expected_value(s).sum()
    tried: dict[str, set[Profile]] = {p: set() for p in policies()}
    for entries in json.loads((SEARCH / "search.json").read_text()).values():
        for e in entries:
            tried[e["policy"]] |= {tuple(p) for p in e["path"]}

    def total(rows: Sequence[Mapping[str, Any]]) -> list[float]:
        return [float(costs(r, price, s.day_seconds).sum() / size) for r in rows]

    print("\nCheapest levels tried on all 40 development days, for all banks together")
    with Lab(runner.ROOT / "runs" / "reaction-search", 4) as lab:
        search = Search(lab)
        seed = search.plan["seed"]
        cost = {
            (policy, p): total(lab.run(cells_at(policy, seed, d, p)[0] for d in search.days))
            for policy, profiles in tried.items()
            for p in profiles
        }
    best = {
        policy: min(profiles, key=lambda p, q=policy: float(np.mean(cost[q, p])))  # type: ignore[misc]
        for policy, profiles in tried.items()
    }
    for policy, settled in frozen().items():
        least = cost[policy, best[policy]]
        print(
            f"{policy}: {np.mean(least):.4f} at {levels_text(best[policy])}, of "
            f"{len(tried[policy])} tried"
        )
        for p in settled:
            print(
                f"  settled {levels_text(p)}: {np.mean(cost[policy, p]) / np.mean(least) - 1:+.1%}"
            )
    _, rule, nexus = policies()
    for p in frozen()[nexus]:
        x = reduction(cost[rule, best[rule]], cost[nexus, p])
        print(
            f"Cheapest {rule} → settled {nexus} ({levels_text(p)}): "
            f"cut {x.estimate:.1%} ({x.low:.1%} to {x.high:.1%})"
        )


if __name__ == "__main__":
    assert len(GROUPS) == 3
    each_move(chosen_price())
    cheapest(chosen_price())
