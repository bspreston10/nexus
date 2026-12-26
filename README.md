# NEXUS × GAIA

GAIA simulates banks, the debts between them and their central bank reserves. NEXUS chooses which
queued payments to settle. Only GAIA's ledger can move money.

The research question: does choosing payments by optimization settle them sooner, for the same
reserves, than simple rules do?

**Answer: on simple simulated days, yes. On days built to look like real ones, barely.**

**On simple simulated days, NEXUS wins.** It cut value-weighted delay by 25.7% (95% interval 24.6 to
26.9) against LSM+, the strongest simple rule in the original study. Against a better rule designed to
challenge it, the cut was still 16.5% (15.6 to 17.4). The worst-served banks gained in both.

**When banks also choose their own reserves, NEXUS still wins, on the second attempt.** It cut their total
cost by 17% to 19% against the better rule. A first test found 14% to 16% but was inconclusive, because
that rule's reserve levels failed a check set beforehand.

**When banks can hold payments back, NEXUS still wins, sometimes narrowly.** It cut delay by 17% or 6%
against the better rule, depending on which of two stable patterns banks settle into. The bar was 5%.

**On days built from published CHAPS figures, the better rule is good enough.** CHAPS is the UK's system for large
payments. There NEXUS cut delay by only 0.7% (0.3 to 1.2) against that rule, far below the bar. A
[likely reason](docs/RESULTS.md#does-it-hold-on-payments-shaped-like-real-ones) is that a few giant payments
cause most of the delay, and choosing better batches hardly helps them.

All payments are simulated, so none of this predicts savings in a real system.

| Document | Holds |
| --- | --- |
| [RESULTS.md](docs/RESULTS.md) | Findings, costs and limits |
| [SPEC.md](docs/SPEC.md) | The approved question, policies, experiment and gates |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built, and the accounting |
| [DECISIONS.md](docs/DECISIONS.md) | Choices made and why |
| [RESEARCH.md](docs/RESEARCH.md) | Prior work |
| [STATUS.md](docs/STATUS.md) | Progress |

## Run it

```bash
uv sync
```

Run every test, including the full phase gates (about ten minutes):

```bash
uv run pytest
```

Run only the quick tests (about half a minute):

```bash
uv run pytest -m "not gate"
```

Repeat one evaluation day in every 100 and compare it with the saved results (a few minutes):

```bash
uv run python -m study verify evaluation --every 100
```

Leave out `--every 100` to repeat all 2,000 days. That takes about four hours on four cores.
