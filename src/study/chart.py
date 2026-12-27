"""python -m study.chart

Draws docs/results.svg, the chart in README.md, from the saved results.
"""

import json
from html import escape
from pathlib import Path

from study import challenge, chaps_study, holding_study, reaction_retest, reaction_study, runner
from study.stats import MATERIAL, Interval, reduction

PATH = runner.ROOT / "docs" / "results.svg"
INK, QUIET, DATA, ACCENT = "#191919", "#666666", "#666666", "#257de0"
TITLE = "The optimizer wins on simple days, but not on realistic ones"
WIDTH, LEFT, SCALE, TOP, STEP = 760, 330, 17.0, 112, 34  # SCALE: pixels per percentage point


def cuts() -> list[tuple[str, Interval]]:
    """NEXUS against the better simple rule in each test, lowest and highest where there are
    several settled outcomes.
    """
    rule, nexus = challenge.chosen(), "NEXUS"
    results = runner.ROOT / "results"

    def equal(rows: list[dict[str, str]]) -> Interval:
        arms = chaps_study.same_days(chaps_study.by_policy(rows))
        delay = {p: [float(arms[p][d]["delay"]) for d in sorted(arms[p])] for p in (rule, nexus)}
        return reduction(delay[rule], delay[nexus])

    price = json.loads((reaction_retest.RESULTS / "manifest.json").read_text())["price"]
    cost = {
        key: reaction_study.daily(days, "cost", price)
        for key, days in reaction_study.read_test(reaction_retest.RESULTS).items()
    }
    held = {
        key: [float(days[d]["delay"]) for d in sorted(days)]
        for key, days in holding_study.read_days().items()
        if any(key[1])  # leaves out the comparison in which nobody holds back
    }

    def ends(found: dict[tuple[str, tuple[int, ...]], list[float]]) -> list[Interval]:
        pairs = [
            reduction(a, b)
            for x, a in found.items()
            for y, b in found.items()
            if x[0] == rule and y[0] == nexus
        ]
        pairs.sort(key=lambda i: i.estimate)
        return [pairs[0], pairs[-1]]

    low_cost, high_cost = ends(cost)
    low_held, high_held = ends(held)
    chaps = [r for r in runner.read_rows(results / "chaps" / "days.csv") if r["variant"] == "main"]
    return [
        ("Equal reserves", equal(runner.read_rows(results / "challenge" / "days.csv"))),
        ("Banks choose reserves*, highest", high_cost),
        ("Banks choose reserves*, lowest", low_cost),
        ("Banks hold payments back, highest", high_held),
        ("Banks hold payments back, lowest", low_held),
        ("Equal reserves", equal(chaps)),
    ]


def draw(found: list[tuple[str, Interval]]) -> str:
    def x(share: float) -> float:
        return round(LEFT + 100 * share * SCALE, 1)

    def text(at: float, y: float, words: str, fill: str = QUIET, extra: str = "") -> str:
        return f'<text x="{at}" y="{y}" fill="{fill}"{extra}>{escape(words)}</text>'

    bold, middle = ' font-weight="600"', ' text-anchor="middle"'
    marks, y = [], TOP
    for k, (name, cut) in enumerate(found):
        last = k == len(found) - 1
        if k == 0 or last:
            y += 14 if last else 0
            heading = "Days built from published CHAPS figures" if last else "Simple simulated days"
            marks.append(text(20, y, heading, INK, bold))
            y += 28
        colour = ACCENT if last else DATA
        marks += [
            text(34, y + 5, name, INK if last else QUIET),
            f'<line x1="{x(cut.low)}" x2="{x(cut.high)}" y1="{y}" y2="{y}" stroke="{colour}" '
            'stroke-width="2.5"/>',
            f'<circle cx="{x(cut.estimate)}" cy="{y}" r="5.5" fill="{colour}"/>',
            text(x(cut.high) + 12, y + 5, f"{100 * cut.estimate:.1f}%", INK, bold if last else ""),
        ]
        y += STEP
    base = y - 8
    axis = [
        f'<line x1="{x(MATERIAL)}" x2="{x(MATERIAL)}" y1="{TOP - 12}" y2="{base}" '
        f'stroke="{QUIET}" stroke-dasharray="4 3"/>',
        text(x(MATERIAL), TOP - 20, f"{100 * MATERIAL:.0f}% bar, set in advance", extra=middle),
        f'<line x1="{x(0)}" x2="{x(0.2)}" y1="{base}" y2="{base}" stroke="#c2c2c2"/>',
        *(text(x(v / 100), base + 20, f"{v}%", extra=middle) for v in (0, 5, 10, 15, 20)),
        text(
            20,
            base + 46,
            "*Cut in total cost: reserves held plus waiting. "
            "An earlier test of this was inconclusive.",
            extra=' font-size="12.5"',
        ),
    ]
    height = base + 62
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" '
            f'aria-label="{TITLE}" font-size="14" '
            'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
            f'<rect width="{WIDTH}" height="{height}" rx="8" fill="#ffffff"/>',
            text(20, 34, TITLE, INK, bold + ' font-size="19"'),
            text(
                20, 58, "Cut in delay by NEXUS against the better simple rule, with 95% intervals"
            ),
            *axis,
            *marks,
            "</svg>\n",
        ]
    )


def main(path: Path = PATH) -> None:
    path.write_text(draw(cuts()))
    print(path)


if __name__ == "__main__":
    main()
