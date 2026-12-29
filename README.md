# NEXUS × GAIA: when is an optimizer worth it?

**Status: complete, December 2026.** No further work is planned.

Banks settle very large payments with money they hold at the central bank. When that money runs short, payments queue,
and something must choose which go first. This project tested whether an optimizer (NEXUS) chooses better than simple
rules, in a simulation built for the purpose (GAIA).

**The answer: not on realistic days.** On simple simulated days NEXUS cut delay by 16.5% against a good simple rule. On
days built from published figures for CHAPS, the UK's system for large payments, it cut delay by only 0.7%. The bar, set
in advance, was 5%.

![Chart of the cut achieved by NEXUS against the better simple rule. On simple days it is between 6.1% and 18.9%, above the 5% bar. On days built from CHAPS figures it is 0.7%, well below it.](docs/results.svg)

## What the tests found

- **Why the gain disappears:** mainly because banks on realistic days pay out and receive nearly the same amount, so the
  simple rule is already close to the best.
- **What helps instead:** splitting payments over £100m cut delay by 14.2%, and letting banks borrow during the day by
  15.2%. Neither needs an optimizer, but borrowing left some loan unpaid at the close on 284 of 400 days.
- **Bond trades follow the same pattern:** they need offsetting or credit, and NEXUS added nothing. If the credit stops,
  settling trades one by one breaks down, while settling them in frequent batches does not.

[RESULTS.md](docs/RESULTS.md) has every finding with its interval and limits, including the tests that were inconclusive.

**All payments and trades are simulated, and some inputs are assumptions.** None of this predicts savings in a real system.

## Why trust the numbers

- **The bar came first.** A win needed the whole 95% interval above 5%, without making delay much worse for the
  worst-served banks. Each test's plan was approved before it ran.
- **Settings were chosen on separate days** from those used for the results.
- **Every test was repeated in full** from its saved settings, and every row matched, on one machine.
- **The optimizer was checked** against every possible answer on 1,000 small queues.
- **Bad results are reported,** including an explanation of mine that a later test found wrong.

## Try it

You need [uv](https://docs.astral.sh/uv/), which installs the right Python for you.

```bash
git clone https://github.com/bspreston10/nexus.git
```

```bash
cd nexus
```

```bash
uv run python -m study.demo
```

In about half a minute, this runs one day of each kind under three policies, and checks each against the saved
results. The first run also downloads the packages.

To run every test, in about 20 minutes:

```bash
uv run pytest
```

[RESULTS.md](docs/RESULTS.md#reproduce-it) says how to repeat each study.

## Find your way around

The code is in `src/`: `gaia` is the simulator, `nexus` the policies, and `study` the experiments. GAIA's ledger is the only
part that can move money, and it rejects any batch that would overdraw a bank or pay twice.

| Document | Holds |
| --- | --- |
| [RESULTS.md](docs/RESULTS.md) | Findings, costs and limits |
| [SPEC.md](docs/SPEC.md) | The question, policies, experiment and decision rule |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built, and the accounting |
| [DECISIONS.md](docs/DECISIONS.md) | Choices made and why |
| [RESEARCH.md](docs/RESEARCH.md) | Prior work |
| [STATUS.md](docs/STATUS.md) | Each phase and its evidence |
