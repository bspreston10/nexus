# Status

**Phases 1 to 5 are complete and signed off. Phase 6 is under way:** does NEXUS still win when banks
choose their own reserves? The owner approved the [plan](PLAN_BANK_REACTION.md) on 24 December 2026.

| Phase 6 step | State |
| --- | --- |
| Build banks' costs and the search | Done, tested |
| Set the price of reserves | Done: 0.85, the top of the range tried |
| Settle LSM+ and the simple rule | Done, from both starting points |
| Settle NEXUS | Done, from both starting points |
| Freeze the price, levels and days | Done: D-32 to D-35 in [DECISIONS.md](DECISIONS.md) |
| Test on 200 new days | Done. **Inconclusive:** the simple rule's levels were not settled there |
| Repeat the test | Running |

Search results so far are in [results/reaction-search](../results/reaction-search/summary.md). They
use development days, so they are not findings.

Findings from the earlier phases are in [RESULTS.md](RESULTS.md).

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

**Next:** finish the repeat, check the rest of Gate 6 and ask the owner how to proceed. The finding is
in [RESULTS.md](RESULTS.md#what-if-banks-choose-their-own-reserves).
