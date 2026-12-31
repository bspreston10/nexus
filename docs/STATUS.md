# Status

**The project is complete.** The owner closed it on 29 December 2026.

**Fourteen phases are finished: 1 to 13, and 17. All are signed off except Phase 6,
which is accepted as inconclusive.**
The owner signed off Phase 11, on intraday credit ([plan](PLAN_CREDIT.md)), with its third test recorded as inconclusive,
Phase 12, on how fast collateral can move ([plan](PLAN_COLLATERAL.md)), and Phase 13, on settling bond trades
([plan](PLAN_SECURITIES.md)), all on 28 December 2026 (UTC). The owner
approved a [plan for Phase 17](PLAN_CONTAGION.md), on failures and lost credit, on 29 December 2026,
and signed off the phase the same day (UTC).
Phases 14 to 16 and 18 to 20 were never planned or approved, and will not be done.

A short paper on the findings, for readers new to the project, is kept as a private document outside this
repository. The owner approved it on 26 December 2026, and approved the version with Phase 9 along with that
phase. A version that adds Phases 10 to 13 was written on 28 December 2026, and the owner approved it on
28 December 2026 (UTC). A version that adds Phase 17 was written on 29 December 2026,
and the owner approved it on 31 December 2026 (UTC).
[RESULTS.md](RESULTS.md) remains the full record.

## Phase 17

When something breaks, does fast settlement contain it or spread it?
[On the same kind of day as Phase 13](RESULTS.md#when-something-breaks-does-fast-settlement-contain-it), if credit stops, settling
together every 2 minutes cuts the delay that follows by 79.4% (78.0 to 80.5), so settling one by one is fragile. If the largest
dealer fails, 0.10% of the others' value goes unsettled (0.08 to 0.12), so the failure is contained. If both happen, one by one
does 5.86 points more damage than settling once at the end of the day (4.76 to 6.90). That last finding reverses when dealers
have a third of the money and bonds.

| Gate 17 condition | Met? | Evidence |
| --- | --- | --- |
| The accounts are right | Yes | `tests/test_shocks.py`: hand-worked days for each event. On random days with shocks the books balance at every step, no bond is lost, and nothing moves to or from a failed dealer. Balances rebuild from the journal. 10,000 random sequences of requests match a separate model |
| Shocks do only what they say | Yes | The same file: before the shock, days match the same day without one. Without a shock, they match Phase 13 exactly |
| Settlement is right | Yes | The same file: a separate, simpler program gives the same trades, balances and loans on 600 random days with shocks |
| Damage is measured right | Yes | The same file: hand-worked cases and a separate calculation |
| Earlier phases are undisturbed | Yes | All 534 tests pass. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 41 of Phase 6's 8,200, 41 of Phase 7's 51,400, 23 of Phase 8's 15,400, 25 of Phase 9's, 73 and 79 from the two parts of Phase 10, 92 of Phase 11's, 100 of Phase 12's and 86 of Phase 13's were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.shocks_study verify` repeated everything from scratch, and all 13,200 rows matched. Reported in RESULTS.md and the README |

Seventy-three faults were planted in copies of the new code. The tests catch 71, five of them only after a test was added. The other
two were in code that did nothing, which was removed. One older test was changed, because its list of refusal reasons did not know
the new one. The results were also recomputed from the saved rows by separate code with other random draws, and agreed. The
test and its repeat took about 2 hours and 15 minutes, of the 8 hours allowed.

## Phase 13

What does settling bond trades one by one cost, and what makes up for it?
[On days sized like the UK government bond market](RESULTS.md#what-does-settling-bond-trades-one-by-one-cost), settling them together
every 2 minutes cuts delay by 86.6% (86.1 to 87.1) without credit. With automatic credit it cuts nothing (−2.5%, −2.8 to −2.1).
NEXUS cuts 0.2% (0.1 to 0.2) against the simple rule, which is no material gain.

| Gate 13 condition | Met? | Evidence |
| --- | --- | --- |
| The accounts are right | Yes | `tests/test_securities.py`: hand-worked days, and random days on which the books balance at every step, each bond's total never changes, nobody is short and every loan is backed. Balances rebuild from the journal |
| Delivery versus payment holds | Yes | The same file: bonds, money and any loan move in one record. 10,000 random sequences of good and bad requests match a separate model |
| Settlement is right | Yes | The same file: a separate, simpler program gives the same trades, balances and loans on random days |
| NEXUS is right | Yes | The same file: on 1,000 small random queues it matches the best batch found by trying them all, with and without credit |
| Earlier phases are undisturbed | Yes | All 499 tests pass. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 41 of Phase 6's 8,200, 41 of Phase 7's 51,400, 23 of Phase 8's 15,400, 25 of Phase 9's, 73 and 79 from the two parts of Phase 10, 92 of Phase 11's and 100 of Phase 12's were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.securities_study verify` repeated everything from scratch, and all 8,600 rows matched. Reported in RESULTS.md and the README |

Sixty-two faults were planted in copies of the new code. The tests catch all of them, ten only after tests were
strengthened. The cuts, dealers' delay, credit and exposure were also recomputed from the saved rows by separate code
with other random draws, and agreed. The test and its repeat took about an hour and 40 minutes, of the 8 hours allowed.

## Phase 12

How much less collateral do banks need if they pledge it only when needed, and how fast must it move?
[On CHAPS-like days](RESULTS.md#does-it-matter-how-fast-collateral-can-move) they set aside 61.2% less at their peaks (59.0 to
63.2) for the same delay, even if it takes an hour to arrive. Moving it at once cuts delay by 18.8% against an hour and
7.3% against ten minutes.

| Gate 12 condition | Met? | Evidence |
| --- | --- | --- |
| The accounts are right | Yes | `tests/test_collateral.py`: hand-worked days, and random days on which every entity balances at every step, every central bank loan is backed and no bond is in two places. Balances rebuild from the journal. Gate 1 now also attacks bonds, in 10,000 more random sequences checked against a separate model |
| Collateral off changes nothing | Yes | All 427 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 41 of Phase 6's 8,200, 41 of Phase 7's 51,400, 23 of Phase 8's 15,400, 25 of Phase 9's, 73 and 79 from the two parts of Phase 10 and 92 of Phase 11's 8,300 were repeated and matched |
| Pledging is right | Yes | `tests/test_collateral.py`: a separate, simpler program gives the same payments, pledges and debts on 800 random days. With no wait, or everything pledged at the start, days match Phase 11's credit exactly |
| The risk measure is right | Yes | The same file: hand-worked cases. A separate calculation from the saved form of the journal agreed on 12 days, the six largest losses included |
| The finding is reproducible and reported | Yes | `python -m study.collateral_study verify` repeated everything from scratch. All 12,250 rows matched, and the 450 describing the days. Reported in RESULTS.md and the README |

Fifty-five faults were planted in copies of the new code. The tests catch 54, four of them only after tests were
strengthened. The last changed nothing, so the code was simplified. The savings, cuts, bank tails and
losses were also recomputed from the saved rows by separate code with other random draws, and agreed. The test and its
repeat took about 80 minutes, of the 6 hours allowed.

## Phase 11

What does borrowing during the day buy, and what does it cost?
[On CHAPS-like days](RESULTS.md#what-does-borrowing-during-the-day-buy) a limit of 25% of opening reserves cuts delay by 15.2%
(14.5 to 16.0), and NEXUS adds nothing to that. Some loan was unpaid at the close on 284 of 400 days. Whether cleverer
borrowing is worth building is inconclusive: perfect planning could avoid 26.8% (24.5 to 29.2) of the credit, against a bar of 25%.

| Gate 11 condition | Met? | Evidence |
| --- | --- | --- |
| The accounts are right | Yes | `tests/test_credit.py`: hand-worked days, and random days on which every entity balances at every step, no limit is broken, total reserves change only by central bank credit, and balances rebuild from the journal. Gate 1 now also attacks loans, in 10,000 random sequences checked against a separate model |
| Credit off changes nothing | Yes | All 383 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 82 of Phase 6's 8,200, 82 of Phase 7's 51,400, 46 of Phase 8's 15,400, 48 of Phase 9's 4,260, and 73 and 79 from the two parts of Phase 10 were repeated and matched |
| Borrowing is right | Yes | `tests/test_credit.py`: a separate, simpler program gives the same payments, debts and credit in use on random days |
| The limit on cleverer borrowing is right | Yes | The same file: hand-worked cases and a second solver. Every limit reported carries a proof, checked by separate code (D-62) |
| The finding is reproducible and reported | Yes | `python -m study.credit_study verify` repeated everything from scratch. All 8,300 rows matched, and the 450 describing the days. Reported in RESULTS.md and the README |

Fifty faults were planted in copies of the new code. The tests catch 49, six of them only after tests were strengthened. The
last is harmless: it can only make the proven limit weaker, never wrong. The cuts, bank tails, avoidable shares, break-evens,
costs and unpaid loans were also recomputed from the saved rows by separate code with other random draws, and agreed.
The test and its repeat took about an hour each, well within the 12 hours allowed.

## Phase 10

What limits settlement, and what removes NEXUS's gain? [On CHAPS-like days](RESULTS.md#what-limits-settlement-then)
NEXUS makes no material difference, at 0.2% (0.0 to 0.3). Splitting payments over £100m cuts delay by 14.2% (13.2 to
15.3). The gain goes away mainly because banks' payments in and out nearly balance
([plan](PLAN_WHAT_LIMITS.md)).

| Gate 10 condition | Met? | Evidence |
| --- | --- | --- |
| The days are right | Yes | On the [200 test days](../results/limits/summary.md), 48.2%, 26.5% and 11.9% of value is in payments over £100m, £250m and £500m, each within 5 points of the real shares. On [development days](../results/limits-development/summary.md) Phase 9's other checks pass, apart from the two the plan expected to fail. Mixed days agree with the original generators at both ends: 15.0% against 15.5%, and 0.1% against 0.2% |
| The limit is right | Yes | `tests/test_limits.py`: hand-worked cases, every schedule listed on small random days, and a second solver. Every limit reported carries a proof, checked by separate code (D-52) |
| Splitting is right | Yes | The same file: pieces add up, keep their bank, time and total, and a very high threshold changes nothing |
| The shares are right | Yes | The same file: they add up to the whole difference and match made-up cases |
| Earlier phases are undisturbed | Yes | All 315 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 82 of Phase 6's 8,200, 82 of Phase 7's 51,400, 46 of Phase 8's 15,400 and 48 of Phase 9's 4,260 were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.limits_study verify-limits` and `verify-mix` repeated everything from scratch. All 7,660 and 7,525 rows matched, and the 3,975 describing the days. Reported in RESULTS.md and the README |

Forty-four faults planted in copies of the new code are each caught, six of them only after tests were strengthened.
The cuts, bank tails, shares of the gap, extra reserves, feature shares and the map's averages were also recomputed
from the saved rows by separate code with other random draws, and agreed. The long runs took about 22 hours, against
the 14 first allowed (D-57).

## Phase 9

Does NEXUS still win on days built from published CHAPS figures?
[No](RESULTS.md#does-it-hold-on-payments-shaped-like-real-ones): it cut delay by 0.7% (0.3 to 1.2) against the
simple rule. The bar was 5%. None of the seven variations reaches it either.

| Gate 9 condition | Met? | Evidence |
| --- | --- | --- |
| The days match the published figures | Yes | All nine checks pass on [200 development days](../results/chaps-development/summary.md) and again on the [200 test days](../results/chaps/summary.md). One failed narrowly at first, on development days, and was corrected with the owner's approval before the test (D-44) |
| The new code is right | Yes | `tests/test_chaps.py`: each feature of the days, and that balancing changes only who pays whom. Thirty-three faults planted in copies are each caught, two of them only after tests were added |
| Earlier phases are undisturbed | Yes | All 229 tests pass, Gates 1 to 3 included. 100 of V1's 10,000 rows, 30 of Phase 5's 600, 97 of Phase 6's 8,200, 69 of Phase 7's 51,400 and 39 of Phase 8's 15,400 were repeated and matched |
| The finding is reproducible and reported | Yes | `python -m study.chaps_study verify` repeated the test from scratch. All 4,260 rows matched, and the 200 describing the days. Reported in RESULTS.md, the README and the paper |

Every cut in delay and its interval was also recomputed from the saved rows by separate code with other random
draws, and agreed.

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
