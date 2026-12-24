# Plan: a second test of banks that choose their own reserves

**Approved by the owner on 24 December 2026.** Choices made along the way are D-36 and later in
[DECISIONS.md](DECISIONS.md). It repeats the test in
[PLAN_BANK_REACTION.md](PLAN_BANK_REACTION.md) with one weakness repaired. Costs, size groups, reserve
levels, price and terms are as defined there.

## Why a second test

In the first test NEXUS cut banks' total cost by 14% to 16%, but the result was inconclusive. One bank
could still save about 1.2% under the simple rule by changing its reserves alone, and the limit was 1%
([result](RESULTS.md#what-if-banks-choose-their-own-reserves)).

The cause may be the levels or only noise. That test could not tell, because one-bank savings under the
simple rule vary a lot from day to day:

| Days | Uncertainty in the simple rule's one-bank savings, in points |
| --- | --- |
| 40, used to choose the levels | ±2.3 to ±3.8 |
| 200, used to check them | ±1.0 to ±1.7 |
| 1,000, proposed for choosing | ±0.5 to ±0.8 |
| 2,000, proposed for checking | ±0.3 to ±0.5 |

The simple rule takes under half a second of processor time per day, so more days are cheap. NEXUS takes
about 18 seconds.

**This is a second attempt, made after seeing the first result.** To keep it honest:

- the question, price, 1% limit, 5% bar and guardrail do not change
- every test day is new
- both results are reported side by side, and the first keeps its verdict
- there is no third attempt. If the check fails again, the report says that settled levels could not be
  established, and the question closes

## What changes

| | First test | Second test |
| --- | --- | --- |
| Simple rule and LSM+: days for choosing levels | 40 | 1,000 new development days |
| Simple rule and LSM+: test days for the 1% check | 200 | 2,000 new days |
| NEXUS: levels | Chosen on 40 days | The same levels. They passed |
| NEXUS: test days for the 1% check | 200 | 200 new days, averaged with the first test's 200 |
| Days for comparing costs | 200 | 200 new days, the first of the 2,000 |

- **Why average NEXUS's check over both tests.** Its levels were frozen before either set of days. On 200
  days alone, levels that are really settled could fail by chance, with odds of about 1 in 10 for the
  noisiest moves. Averaging brings that under 1 in 100. It also means half of NEXUS's check is already
  known to have passed, and the report will say so.
- **LSM+** is searched again only so that it is treated like the simple rule. The verdict does not depend
  on it. The price stays at 0.85 wherever LSM+ settles.

## Steps

| Step | What happens | Time |
| --- | --- | --- |
| 1. Choose levels | Search for the simple rule's and LSM+'s settled levels from both starting points, 1% and 12% | 1 to 3 hours |
| 2. Freeze | Commit the levels and days | Minutes |
| 3. Check the rule first | Run the simple rule on all 2,000 test days. **If its levels fail the 1% check, stop and report.** NEXUS could not change that verdict | Under 1 hour |
| 4. Test | Run NEXUS and LSM+ and compare costs | About 3.5 hours |
| 5. Repeat | Run steps 3 and 4 again and require identical results | About 4 hours |

**Total: about 9 to 11 hours.** If step 1 shows that it would pass 12, I stop and ask.

If the simple rule settles from only one starting point, that outcome is tested and the other is reported
as unsettled. If it settles from neither, I stop and report that.

## How it will be judged

As before, on the cut in total cost against the simple rule, for every pairing of settled outcomes. The
verdict needs both the simple rule and NEXUS to pass the 1% check.

| Interval for the cut in total cost | Conclusion |
| --- | --- |
| Entirely above +5%, and the bank-tail guardrail holds | The gain survives this reaction |
| Entirely within ±5% | The reaction leaves no material gain. Prefer the simple rule |
| Entirely below −5% | NEXUS is worse once banks react |
| Anything else, or a failed check | Inconclusive |

**What I expect.** The largest banks will probably hold more under the simple rule than in the first test.
That should lower its cost and shrink NEXUS's advantage. On development days, the cheapest levels tried
for the rule still left NEXUS 7% ahead (5.3 to 8.5), so a result close to the 5% bar is possible. With 200
days the interval should be about ±1 point.

## Gate 7

| Condition | Check |
| --- | --- |
| Levels are settled | No one-bank move saves more than 1% on average, for the simple rule on 2,000 days and for NEXUS on both tests' 400 |
| New code is right | Tests cover the averaged check and the early stop. A planted fault in each is caught |
| Earlier phases are undisturbed | All tests pass, and samples of the V1, Phase 5 and Phase 6 results still reproduce |
| The finding is reproducible and reported | Step 5 matches in every row. Both tests are reported together, whatever they show |

## Changes to the code

A second plan file in `scenarios/`, a small module, `study.reaction_retest`, and changes to
`study.reaction_study` so that both tests are judged by the same code.
Banks' costs, the search method and the policies stay as they are, so the first test still reproduces. No
new dependency.

## What this still cannot show

- **Other prices of reserves.** A second price would need a new NEXUS search, test and repeat, about 10 more
  hours. I left it out to keep this test to one question.
- **Other reactions,** such as banks holding payments back.
- **How real banks would behave.** The limits listed for the first test all still apply.
