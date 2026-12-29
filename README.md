# NEXUS × GAIA: when is an optimizer worth it?

Banks settle very large payments with money they hold at the central bank. When that money runs short,
payments queue, and something must choose which go first. This project tests whether an optimizer chooses
better than simple rules, in a simulation built for the purpose.

**It depends on the payments. On simple simulated days, the optimizer cut delay by 16.5% against a good simple
rule. On days built from published figures for CHAPS, the UK's system for large payments, it cut delay by only
0.7%.** There the simple rule is good enough, and it needs no solver.

![Chart of the cut achieved by NEXUS against the better simple rule. On simple days it is between 6.1% and 18.9%, above the 5% bar. On days built from CHAPS figures it is 0.7%, well below it.](docs/results.svg)

All payments are simulated, so none of this predicts savings in a real system.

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

## How it works

- **GAIA** simulates the banks, their payments and their reserves. Its ledger is the only part that can move
  money, and it rejects any batch that would overdraw a bank or pay twice.
- **NEXUS** looks at the queue every few minutes and picks the batch that settles the most value, using Google's
  OR-Tools solver.
- **Simple rules** face the same days with the same reserves. LSM+ is the strongest conventional rule tested. The
  "better simple rule" was designed afterwards, to give NEXUS a harder opponent.

## What the tests found

- **The optimizer beats conventional rules on simple days.** Against LSM+, NEXUS cut delay by 25.7% (95%
  interval 24.6 to 26.9).
- **A better simple rule gets about half of that gain.** NEXUS still cut delay by 16.5% (15.6 to 17.4) against it.
- **The advantage survived when banks reacted, once only narrowly.** When banks chose their own reserves, NEXUS
  cut their total cost by 17% to 19%. That was a second attempt: the first found 14% to 16% but failed one of its
  own checks. When banks could hold payments back, it cut delay by 17% or 6%, depending on where they settled.
- **It almost vanished on realistic days,** at 0.7% (0.3 to 1.2). The main reason is that banks there pay out and
  receive nearly the same amount over a day. Larger reserves are the second.
- **Splitting large payments helps there, with no solver.** On corrected realistic days, splitting payments over £100m
  cut delay by 14.2% (13.2 to 15.3), and NEXUS by 0.2% (0.0 to 0.3).
- **So does borrowing during the day, but loans go unpaid.** Letting banks borrow up to a quarter of their opening reserves
  cut delay by 15.2% (14.5 to 16.0), and NEXUS added nothing to that. On 284 of 400 days some loan was unpaid at the
  close. Whether cleverer planning of loans is worth building came out inconclusive.
- **Those loans need far less backing if banks pledge collateral only when needed.** Even if it takes an hour to arrive,
  banks set aside 61% less at their peaks (59 to 63) for the same delay. Moving it at once rather than in ten minutes
  cut delay by a further 7.3%. The transfer times are assumptions.
- **Settling bond trades one by one works only with credit.** Without it, settling them together every 2 minutes cut delay
  by 86.6% (86.1 to 87.1). With automatic credit from the central bank, that gain disappears. NEXUS added nothing. This
  assumes that dealers cover their positions during the day.
- **If that credit stops, one by one breaks down and frequent batches do not.** Batches cut the delay that follows by 79.4%
  (78.0 to 80.5). They also keep the failure of the largest dealer contained: 0.1% of the value between the others goes
  unsettled. With both shocks at once, one by one did worse than settling at the end of the day, but better when
  dealers had little money and few bonds of their own.

[RESULTS.md](docs/RESULTS.md) has the full findings, costs and limits.

## Why trust the numbers

- **The bar came first.** A win needed the whole 95% interval above 5%, and delay at the worst-served tenth of
  banks rising by no more than 2 points. Each test's plan was approved before it ran.
- **Settings were chosen on separate days** from those used for the results.
- **Every test was repeated in full** from its saved settings, and every row matched, on one machine. The repeat of the
  newest, on failures and lost credit, is still running.
- **The optimizer was checked** against every possible answer on 1,000 small queues.
- **Bad results are reported,** including the inconclusive tests, and the explanation that a later test found wrong.

## Find your way around

| Document | Holds |
| --- | --- |
| [RESULTS.md](docs/RESULTS.md) | Findings, costs and limits |
| [SPEC.md](docs/SPEC.md) | The question, policies, experiment and decision rule |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built, and the accounting |
| [DECISIONS.md](docs/DECISIONS.md) | Choices made and why |
| [RESEARCH.md](docs/RESEARCH.md) | Prior work |
| [STATUS.md](docs/STATUS.md) | Each phase and its evidence |

The code is in `src/`: `gaia` is the simulator, `nexus` the policies, and `study` the experiments.

## Run the checks

Every test, in about 20 minutes:

```bash
uv run pytest
```

Only the quick ones, in about six minutes:

```bash
uv run pytest -m "not gate"
```

Repeat one day in every 100 of the first study and compare it with the saved results, in a few minutes:

```bash
uv run python -m study verify evaluation --every 100
```

Leave out `--every 100` to repeat all 2,000 days, which takes about four hours on four cores.
