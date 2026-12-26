# Status

**Phases 1 to 5, 7 and 8 are complete and signed off. Phase 6 is accepted as inconclusive.** The owner signed
off Phase 8, on banks that hold payments back ([plan](PLAN_HOLD_BACK.md)), on 26 December 2026. Phase 9 is
approved and in progress.

**In progress: Phase 9.** Does NEXUS still win on days built from published CHAPS figures? The owner approved
[the plan](PLAN_REAL_DATA.md) on 26 December 2026. The days are built. **One of the nine checks against the published
figures failed narrowly, so work has stopped for the owner's decision.** No policies have been compared on them.
A quick trial suggests most of the lead over the simple rule may disappear there. It is exploratory and is
not a result.

A short paper on the findings, for readers new to the project, is kept as a private document outside this
repository. The owner approved it on 26 December 2026. [RESULTS.md](RESULTS.md) remains the full record.

## Phase 9

The [checks](../results/chaps-development/summary.md) used 200 development days. The four largest banks send 73.8% of
value, and the plan accepts 74% to 82%.

**Cause:** a bank cannot pay itself. Receivers are drawn in proportion to size, so the four largest receive only
71.5% of value while sending 75.5%. Reversing payments to balance the banks then brings both to about 73.5%.

**Possible fix, tried outside the project:** draw receivers so that each bank receives the same share as it
sends. The four largest then send 75.6%, and all eight checks on the shape of the days pass. The ninth, the wait
under LSM+, has not been repeated.

## Phase 8

Does NEXUS still win when banks can hold payments back? [Yes](RESULTS.md#what-if-banks-hold-payments-back):
it cut delay by 17.5% or 6.1% against the simple rule, depending on where banks settle. The lower figure
only just clears the 5% bar.

| Gate 8 condition | Met? | Evidence |
| --- | --- | --- |
| The costs are right | Yes | `tests/test_holding.py`: a day worked by hand, and a separate calculation from the journal on random days, held payments counted from arrival |
| Holding back is right | Yes | The same file: held payments go at the start of the last hour, none is lost, and with nobody holding the day is unchanged. Seventeen faults planted in copies are each caught, one of them only after a test was added |
| Choices are settled | Yes | On the test days the most any bank saves by moving is −0.18% for the simple rule, and −3.42% and 0.65% for NEXUS. The limit is 3%, and every interval ends below it |
| Earlier phases are undisturbed | Yes | All 201 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 97 of Phase 6's 8,200 and 69 of Phase 7's 51,400 were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.holding_study verify` repeated the test from scratch. All 15,400 rows matched |

The cuts in delay, the bank tails and every one-bank saving were also recomputed from the saved rows by
separate code with other random draws, and agreed. The long runs and checks took about 17 of the 19 hours allowed
(D-43).

## Phase 7

Does NEXUS still win when banks choose their own reserves? [Yes](RESULTS.md#second-test): it cut their
total cost by 17% to 19% against the simple rule ([plan](PLAN_REACTION_RETEST.md)).

| Gate 7 condition | Met? | Evidence |
| --- | --- | --- |
| Levels are settled | Yes | The simple rule at 0.63% and 0.65% on 2,000 days. NEXUS at 0.25% and 0.76% on both tests' 400 days, as the plan set. On the new 200 alone, its second outcome is over the limit, at 1.20% |
| New code is right | Yes | `tests/test_retest.py`. Ten faults planted in copies of the module are each caught, three of them only after the tests were tightened |
| Earlier phases are undisturbed | Yes | All 181 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600 and 97 of Phase 6's 8,200 were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.reaction_retest verify` repeated the test from scratch. All 51,400 rows matched. Both tests are reported together |

The cuts in total cost and delay, the bank tails and every one-bank saving were also recomputed from the
saved rows by separate code with other random draws, and agreed.

## Phase 6

Does NEXUS still win when banks choose their own reserves? The result is
[inconclusive](RESULTS.md#what-if-banks-choose-their-own-reserves), because one gate condition was not
met ([plan](PLAN_BANK_REACTION.md)).

| Gate 6 condition | Met? | Evidence |
| --- | --- | --- |
| The costs are right | Yes | `tests/test_reaction.py`: a hand-worked day, and a separate calculation from the journal on random days |
| The search is right | Yes | The same file: made-up games with one, two and no settled outcomes. Of eleven bugs planted in copies of the module, ten were caught. The other still settled correctly, and a stronger version of it is now caught |
| Levels are settled on the test days | **No** | LSM+ and NEXUS stay within 1%. The simple rule does not, at 1.21% and 1.18% |
| Earlier phases are undisturbed | Yes | All 175 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows and 30 of Phase 5's 600 were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.reaction_study verify` repeated the test from scratch. All 8,200 rows matched |

The four cuts in total cost, the bank tails and the one-bank savings were also recomputed from
`days.csv` by separate code with other random draws, and agreed.

## Earlier phases

Findings are in [RESULTS.md](RESULTS.md).

| Gate 5 condition | Evidence |
| --- | --- |
| The rule is correct | `tests/test_swap.py`: hand-worked cases, and 1,000 random queues for each of the four versions against every possible batch. Eleven bugs planted in copies of the rule were each caught, two of them only after cases were added |
| V1 is undisturbed | Gates 1 to 3 pass. On the new code, 20 of V1's saved days, one in every hundred, still reproduce exactly |
| The test is reproducible | `python -m study verify challenge` repeated all 200 days. All 600 rows matched |
| The finding is reported | [RESULTS.md](RESULTS.md#could-a-better-simple-rule-do-as-well) |

The headline cut, bank tail and intervals of the test were also recomputed from `days.csv` by
separate code with other random draws, and agreed.

**V1's Gate 4.** All 2,000 days were repeated from the manifest with V1's own code, at commit
`22dc972`, and all 10,000 rows matched. With newer code, `verify` warns that the source has changed
and still compares every value.

**Next:** the owner's decision on the failed check.
