# Results

**In the base case, NEXUS cut value-weighted delay by 25.7% relative to LSM+ (95% interval 24.6 to
26.9), with the same payments and the same reserves.** The bar was 5%. Delay at the worst-served
tenth of banks fell by 9.5 percentage points (8.7 to 10.3), so the guardrail held. By the rule fixed
in [SPEC.md](SPEC.md) before any result was seen, this is a material improvement.

This holds for simulated banks that do not react to the policy. It does not predict savings in CHAPS
or any real system.

Every figure below comes from [`results/evaluation/summary.md`](../results/evaluation/summary.md)
unless it is marked exploratory.

## Base case

Averages over 200 simulated days of about 2,000 payments each. Delay runs from 0 (every payment
settles instantly) to 1 (nothing settles).

| Policy | Delay | Delay, worst tenth of banks | Value settled by cutoff | Payments settled by cutoff |
| --- | --- | --- | --- | --- |
| FIFO RTGS | 0.656 | 0.915 | 28.8% | 34.9% |
| FIFO at decision times | 0.658 | 0.916 | 28.8% | 34.9% |
| LSM | 0.610 | 0.894 | 36.3% | 41.9% |
| LSM+ | 0.510 | 0.784 | 46.8% | 79.6% |
| NEXUS | 0.379 | 0.689 | 64.3% | 88.8% |

NEXUS had less delay than LSM+ on all 200 days. The daily cut ranged from 5% to 48%.

## Where the gain comes from

| Step | What it adds | Cut in delay |
| --- | --- | --- |
| FIFO RTGS → FIFO at decision times | Waiting up to 5 minutes for a decision | −0.4% (−0.4 to −0.3), slightly worse |
| → LSM | Posting payments simultaneously | 7.4% (6.3 to 8.5) |
| → LSM+ | Letting payments skip the queue | 16.4% (15.2 to 17.6) |
| → NEXUS | Choosing the best set exactly | 25.7% (24.6 to 26.9) |

The strongest competing explanation was that skipping the queue does the work and an optimizer adds
little. Skipping the queue does help, but exact choice adds more on top.

## Does it hold in other settings?

Only the base case tests the hypothesis. The 18 variants, of 100 days each, are descriptive. The cut
was above 5% in all of them, interval included, and the worst-served banks did better in all of
them.

- **It shrinks as reserves grow:** 31.3% with reserves of 2% of daily value, 24.8% at 4% (on the same
  days) and 14.0% at 12%.
- **It is smallest among the 4%-reserve variants when payment sizes vary most:** 16.4%, against
  32.7% when they vary least.
- **It matches extra reserves:** NEXUS with 2% had less delay (0.418) than LSM+ with 6% (0.439). To
  bring delay to 0.48 or below, the lowest level tested that worked was 2% for NEXUS, 6% for LSM+ and
  8% for the rest. Levels between and below those tested were not tried.

## What it costs

- **The most-overtaken payments are overtaken more.** The worst case in the base days was passed by
  686 newer payments from its own bank, against 509 under LSM+. The worst case was higher under NEXUS
  in every variant too.
- **Being overtaken often is less common overall, but not always.** The share of payments passed 10
  or more times fell from 22.1% to 16.7%. With larger daily shocks it rose, from 28.1% to 31.5%.
- **Some banks and payments lose (exploratory).** Over 40 base days, 3.5% of banks' days had more
  delay than under LSM+, by up to 14 points. No bank was worse off on average. Of all payments, 12%
  settled later and 33% sooner. LSM+ settled 2% that NEXUS left unpaid, and NEXUS settled 11% that
  LSM+ left unpaid.
- **Large payments still wait longest (exploratory).** Every size group gained on average, but the
  largest tenth still had a delay of 0.41 and 63% of them settled, against 0.02 and 99% for the
  smallest tenth.
- **It needs a solver.** 95% of base-case decisions took under 0.5 seconds and the slowest took 11,
  against 0.0004 seconds for LSM+. Decisions are 300 seconds apart.

## How often the choice was proven best

In the base case, 97.8% of decisions were proven to settle the most value possible. Four variants
fell below 95%, so NEXUS there is **time-limited**: it submits the best batch found, not always the
best that exists.

| Variant | Proven |
| --- | --- |
| Decisions every 30 minutes | 63.9% |
| More concentrated banks | 87.4% |
| Decisions every 10 minutes | 92.0% |
| 10 banks | 93.2% |

## Could a simpler rule do as well? (exploratory)

LSM+ adds back the oldest dropped payment first, though the outcome is weighted by value. A rule that
favours large payments might therefore close the gap. On 40 development days, adding back the largest
first cut delay by only 0.5% (−0.2 to 1.1). NEXUS cut it by a further 26.3% (24.1 to 28.5).

That rules out one simple rule, not all of them. LSM+ and this rule share the same first step, which
drops each short bank's newest payments. A rule that also revisits that step was not tested, and is
the most useful next challenge to this result.

## Limits

- **Banks do not react.** Real banks might hold payments back, split them or commit fewer reserves
  once they know the rule.
- **Payments are synthetic.** Amounts, shocks and arrival patterns are judgments, not estimates from
  data.
- **Reserves are deliberately scarce,** at 4% of daily value, and no bank can borrow during the
  day. Most value stays unpaid under the simple rules, which leaves unusual room to improve.
- **NEXUS looks at one decision at a time.** It ignores what is still to come, so these figures are
  not the best achievable over a day.
- **The intervals cover day-to-day variation within this model,** not doubt about the model itself.
- **Each variant ran for 100 days,** below the 200 the spec sets for the final run (D-26). The base
  case has the full 200.
- **The thirty pilot days are not part of these figures.** They set the sample size and target delay.

## Reproduce it

All 2,000 scenario-days were run a second time from the saved manifest. Every one of the 10,000 rows
matched exactly, including the fingerprint of each day's journal. Both runs used the same machine,
code and package versions. Other hardware has not been tried.

This repeats the whole run, which takes about four hours on four cores:

```bash
uv run python -m study verify evaluation
```

The exploratory figures come from two scripts, which take a few minutes each:

```bash
uv run python probes/who_waits.py
```

```bash
uv run python probes/largest_first.py
```
