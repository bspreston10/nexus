# Plan: does NEXUS still win when banks choose their own reserves?

**Approved by the owner on 24 December 2026.** Choices made along the way are D-30 and later in
[DECISIONS.md](DECISIONS.md). Results so far are in
[RESULTS.md](RESULTS.md). "The simple rule" is the one chosen in Phase 5.

## Question

Every result so far gives each policy the same reserves. Real banks choose how much to set aside, and
reserves are costly to hold. If a policy settles payments well with little, each bank has less reason
to hold much, and can also lean on the reserves of others. Does NEXUS still win once banks have
adjusted?

**V1's figures suggest this matters.** They show how much delay the whole system avoids for each extra
unit of reserves, measured in unit-days (one unit of payment waiting one day):

| Reserves raised from | LSM+ | Simple rule | NEXUS |
| --- | --- | --- | --- |
| 2% to 4% of daily value | 2.6 | 2.1 | 1.0 |
| 4% to 6% | 1.6 | 1.5 | 0.8 |

Extra reserves are worth about half as much under NEXUS, so I expect banks to hold less there. Its
lead has room to absorb some of that: delay under NEXUS with 2% (0.418) was below the simple rule
with 4% (0.450). Reserves under 2% have never been tested. These are totals for all banks. Each bank
will count only its own share, which is what this study measures.

## How banks decide

Each bank picks its opening reserves before the day, knowing the policy but not the day's payments. It
wants the lowest average cost:

```
cost = price × reserves held for the day + its own outgoing payments × days waited
```

[Galbiati and Soramäki (2010)](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/liquidity-saving-mechanisms-and-bank-behaviour.pdf)
use the same form (pp. 9–10). In their model banks hold less than is best for everyone, because
reserves one bank pays out also help the next (p. 16), and more than one stable outcome can exist
(pp. 3–4).

- **Levels.** A bank may hold 0, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 5, 6, 8, 10, 12 or 16% of the value
  it expects to send.
- **Groups.** Banks of similar size choose the same level: the 3 largest (about half of all value),
  the next 5 and the other 12. The groups may differ. Twenty separate choices would take too long to
  search.
- **Settled outcome.** Levels are settled when no single bank could cut its own cost by more than 1%
  by moving one level up or down alone. Economists call this an approximate Nash equilibrium.
- **Price.** Its true value is unknown. It is set so that banks under LSM+ settle as near as possible
  to V1's 4% in total. LSM+ stands in for current practice. The same price is then used for every
  policy.

## Steps

| Step | What happens | Days |
| --- | --- | --- |
| 1. Build | Write the bank's cost and the search, with tests | None |
| 2. Try it cheaply | Set the price with LSM+. Find the settled levels for LSM+ and the simple rule. Stop and report if the search does not settle | 40 development days |
| 3. NEXUS | Find its settled levels at that price. Time the first pass. If the total would exceed 12 hours, stop and ask | The same 40 days |
| 4. Freeze | Commit the price, every settled level and the number of test days | None |
| 5. Test | Run all three policies, each at its own settled levels. Repeat the one-bank moves, to check that the levels are still settled | 200 new days, or more if needed for ±2.5 points |
| 6. Repeat | Run step 5 again and require identical results | The same days |

Each search starts twice, once with every bank at 1% and once at 12%. If the two end in different
places, both are tested. The conclusion must then hold for every pairing, or the result is
inconclusive.

## How it will be judged

**Primary outcome: total cost,** which is all banks' reserve and delay costs together. Delay alone
would mislead here. If banks use NEXUS to hold fewer reserves instead of settling sooner, they still
gain, but the delay figure would show nothing.

The comparison is NEXUS against the simple rule, the harder of the two rivals. The interval and the 5%
bar are the same as before.

| Interval for the cut in total cost | Conclusion |
| --- | --- |
| Entirely above +5%, and the bank-tail guardrail holds | The gain survives this reaction |
| Entirely within ±5% | The reaction leaves no material gain. Prefer the simple rule |
| Entirely below −5% | NEXUS is worse once banks react |
| Anything else | Inconclusive |

The guardrail is still that delay at the worst-served tenth of banks may not rise by more than 2
points. Reported beside the result, without a test attached:

- **Delay on its own.** The headline will say whether the gain comes as faster settlement, fewer
  reserves or both
- NEXUS against LSM+, on the same measures
- reserves and cost for each size group, so that a group that loses is visible
- how far each settled outcome is from the cheapest one tested for all banks together
- the same results with the price halved and doubled, and with unpaid payments costing one extra day.
  LSM+ and the simple rule take minutes. NEXUS is included only if step 3 shows it fits in the 12
  hours, and the report will say if it was not

## Gate 6

| Condition | Check |
| --- | --- |
| The costs are right | A hand-worked day matches. A separate calculation from the journal agrees on random days |
| The search is right | It finds the known answer in small made-up games, including one with two settled outcomes and one with none |
| Levels are settled | On the test days, no one-bank move saves that bank more than 1% on average. A failure is reported and makes the result inconclusive |
| Earlier phases are undisturbed | Gates 1 to 3 pass, and samples of the V1 and Phase 5 days still reproduce |
| The finding is reproducible and reported | Step 6 matches in every row. Result, interval, guardrail and limits are reported, whatever they show |

## Changes to the code

One new module in `src/study/` for banks' costs and the search, and its tests. It replaces a day's
opening reserves and leaves the payments alone. The economy, ledger and policies do not change. No new
dependency.

**Computing time:** probably 6 to 12 hours, nearly all of it NEXUS. One pass over the 40 days needs 7
runs of each day, about 20 minutes on the four cores used so far. The number of passes is the main
unknown, which is why step 3 has a limit.

## What this cannot show

- **Other reactions.** Banks still send every payment at once. Holding payments back or splitting them
  would need a plan of its own.
- **What real banks would do.** The price is set by assumption, every payment is equally urgent, and
  banks know the average result of each choice.
- **Differences within a size group,** or outcomes that only a coordinated move by several banks would
  reach.
