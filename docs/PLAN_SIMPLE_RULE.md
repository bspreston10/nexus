# Plan: can a better simple rule match NEXUS?

**Approved by the owner on 23 December 2026.** Choices made along the way are D-28 and later in
[DECISIONS.md](DECISIONS.md). V1 results are in
[RESULTS.md](RESULTS.md); terms and metrics are defined in [SPEC.md](SPEC.md).

## Question

NEXUS cut delay by 25.7% against LSM+. LSM+ starts by dropping each short bank's newest payments,
whatever they are worth, and never reconsiders one it kept. Does NEXUS still win against a rule that
fixes both weaknesses without a solver?

- **Hypothesis:** NEXUS cuts delay by at least 5% relative to the best simple rule found here.
- **If it does not,** the simple rule is the better choice. It is faster and easier to explain.

A 5% cut is a demanding bar for the rule. On V1's figures, the rule would have to close about 85% of
the gap between LSM+ and NEXUS to bring NEXUS's advantage down to 5%.

## The rule

1. **Drop.** Start with the whole queue. While any bank would end below zero, take the bank with the
   largest shortfall and drop one of its payments, chosen by one of the methods below.
2. **Add back.** Add back the largest dropped payment that fits. Repeat until none fits.
3. **Swap.** Replace a kept payment with a larger dropped one from the same bank, if every bank still
   ends at or above zero. Make the swap that adds the most value, then return to step 2. Stop when no
   swap helps.
4. **Safeguard.** Submit the LSM+ batch if it settles more value, as NEXUS does.

Ties go to the older payment, then the lower bank number. Every swap raises the value settled, so
the rule always stops.

Four ways to choose which payment to drop:

| Method | Drops |
| --- | --- |
| Newest | The newest, as LSM does |
| Least value | The smallest payment that covers the shortfall alone, or the largest if none does |
| Smallest | The smallest |
| Best-placed receiver | The payment whose receiver would have the most reserves to spare |

**Example.** Bank A holds 10 and owes 4, 7, 5 and 3, oldest first. The best possible is 10 (7 and 3).
"Smallest" finds it. "Newest" and "least value" both end with 4 and 5, which is 9, because no single
swap improves on that. No simple rule finds the best answer every time, which is why four are tried.

## Steps

| Step | What happens | Days |
| --- | --- | --- |
| 1. Build | Write the rule and its tests | None |
| 2. Choose | Run all four methods. Keep the one with the lowest mean delay. Report all four, and the winner without swaps | 40 development days (seed 1, days 100 to 139) |
| 3. Freeze | Commit the chosen method and the number of test days before running any | None |
| 4. Test | Run LSM+, the chosen rule and NEXUS | 200 new base-case days (2000 to 2199), or more if step 2 suggests the interval would be wider than ±2.5 points |
| 5. Compare | Run only the chosen rule on V1's 2,000 saved days, to see whether the answer changes across the 18 variants. Descriptive | Days already used in V1 |
| 6. Repeat | Run step 4 again from its manifest and require identical results | The same days |

Choosing on separate days gives the rule a fair chance without letting luck in the choice reach the
test. No method will be added after step 2. If all four do poorly, that is the result.

NEXUS, LSM+, the base case and the metrics stay exactly as they were in V1.

## How it will be judged

The primary outcome is the percentage cut in mean delay from the chosen rule to NEXUS, with a 95%
interval from resampling paired days.

| Interval | Conclusion |
| --- | --- |
| Entirely above +5%, and the bank-tail guardrail holds | The solver earns its place, against these rules |
| Entirely within ±5% | The simple rule is good enough. Prefer it |
| Entirely below −5% | The simple rule is better. Prefer it |
| Anything else | Inconclusive |

If NEXUS clears the bar but fails the guardrail, that is reported as a failure of the guardrail, as in
V1. Also reported, without a test attached:

- the share of the LSM+ to NEXUS gap that the rule closes, with its interval
- the worst-served banks, value settled and how often payments are overtaken
- decision time for each policy

## Gate 5

| Condition | Check |
| --- | --- |
| The rule is correct | Hand-worked cases match for each method. On 1,000 small random queues, every batch is payable, settles at least as much as LSM+ and never more than the best found by listing every batch |
| V1 is undisturbed | Gates 1 to 4 still pass. A sample of V1's saved days still reproduces exactly |
| The test is reproducible | Step 6 matches in every row |
| The finding is reported | Result, interval, guardrail and limits, whatever they show |

## Changes to the code

- One new file for the rule, `src/nexus/swap.py`, and its tests.
- The study runner lets each study name its policies. V1's five stay the default, so its manifest
  still works.
- No new dependency.

Computing should take about an hour in total, on the four cores used for V1. Most of that is NEXUS.

## What this cannot show

- That no simple rule can match NEXUS. It covers four versions of one design.
- How the rule would do if tuned for each variant. It is chosen on the base case only.
- Anything about real banks. The limits in [RESULTS.md](RESULTS.md#limits) all still apply.
