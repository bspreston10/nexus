# Status

**Phases 1 to 5 and 7 are complete and signed off. Phase 6 is accepted as inconclusive. Phase 8, on banks that
hold payments back, is under way.** The owner signed off Phase 7 and approved the
[hold-back plan](PLAN_HOLD_BACK.md) on 25 December 2026.

| Phase 8 step | State |
| --- | --- |
| Build urgency, holding back and the new cost | Done. Seventeen faults planted in copies are each caught, one of them only after a test was added |
| Find what banks settle on under the simple rule | Done. Both starts end with 50% / 25% / 25% held back ([figures](../results/holding/search.md)) |
| The same under NEXUS | Done, with two settled outcomes. Starting from nobody holding: 25% / 25% / 25%. Starting from everyone holding half: 50% / 25% / 25% |
| Freeze, test, repeat | Waiting for the owner. Two limits in the plan say to ask first |

**The two limits.** Testing both NEXUS outcomes takes the total to about 18 to 19 hours, over the plan's 16. And
200 days would leave two of the twelve one-bank savings uncertain by more than 3 points: ±3.9 and ±5.9.
Both are moves that cost the bank far more than they could save, 9% and 27% on the development days.
No choice is frozen and no test day has been run.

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

**Next:** `python -m study.holding_study nexus`, which carries on where it stopped if interrupted.
