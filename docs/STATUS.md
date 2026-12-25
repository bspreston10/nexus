# Status

**Phases 1 to 5 are complete and signed off. Phase 6 is accepted as inconclusive. Phase 7, a second test
of the same question, is under way.** The owner accepted Phase 6 and approved the
[plan for the second test](PLAN_REACTION_RETEST.md) on 24 December 2026.

| Phase 7 step | State |
| --- | --- |
| Build the averaged check and the early stop | Done. Ten faults planted in copies are each caught, three of them only after the tests were tightened |
| Choose the simple rule's and LSM+'s levels on 1,000 days | Done. Both settled from both starts ([figures](../results/reaction-retest/search.md)) |
| Freeze the levels | Done, in `scenarios/retest.toml` (D-36) |
| Check the rule on 2,000 days, then test | Done. The simple rule and NEXUS pass the 1% check, and NEXUS cuts total cost by 17% to 19% ([result](RESULTS.md#second-test)) |
| Repeat from scratch | Running. The owner allowed about 13 hours in all (D-37) |
| All tests, and samples of earlier phases | Not started |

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

**Next:** `python -m study.reaction_retest verify`, which carries on where it stopped if interrupted. Until
it matches, the second test's result is provisional.
