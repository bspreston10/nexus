# Decisions

D-1 to D-8 were approved by the owner on 23 December 2026 after the Phase 0 review.

| ID | Decision | Alternative | Why |
| --- | --- | --- | --- |
| D-1 | Primary outcome is value-weighted delay | Value completed by cutoff | If every bank can fund its net payments for the day, a final batch settles everything, so all batch policies tie at 100% |
| D-2 | Primary comparator is LSM+ | Documented LSM | Against LSM alone, NEXUS would get credit for merely skipping the queue |
| D-3 | LSM+ and NEXUS may skip queue order | Strict order for all | Under strict order LSM is already optimal ([proof](RESEARCH.md#why-queue-order-decides-the-result)), leaving nothing to test |
| D-4 | Submit the better of LSM+ and NEXUS | Fall back only on solver failure | An empty batch is always valid, so "no valid incumbent" would never trigger |
| D-5 | 5% improvement; 2-point guardrail | Other figures | Judgment, not taken from the literature |
| D-6 | Base case of 20 banks, 4% reserves, 5-minute decisions | Another system's profile | Deliberately scarcer than CHAPS (see [RESEARCH.md](RESEARCH.md)) |
| D-7 | Defer periodic net settlement | A fifth policy | It needs its own legal and accounting model |
| D-8 | Build one phase at a time | Phases 1 and 2 together | Ledger errors surface before anything depends on them |

## Made during Phase 1

Reversible choices, open to the owner's objection.

| ID | Decision | Why |
| --- | --- | --- |
| D-9 | Customer deposits are set to cover each day's purchases | Otherwise deposits could block a payment depending on earlier settlements, and policies would no longer face the same payments. Policies cannot see deposits |
| D-10 | Payment is instructed at the moment of sale | Simplest process that still keeps recognition and release separate. The types allow a gap |
| D-11 | Bank sizes set the reserve split, before daily shocks | Reserves are committed before the day's payments are known |
| D-12 | The gate checks the ledger against a separate model in the tests | Comparing the ledger with its own replay would miss a rule that is wrong both times |

## Made during Phase 2

| ID | Decision | Why |
| --- | --- | --- |
| D-14 | Queue order is release time, then payment ID | Simultaneous releases need a fixed order. IDs carry no economic meaning |
| D-15 | After each addition, LSM+ starts again from the oldest dropped payment | This is the literal reading of "oldest first, until none fits". The code reaches the same result faster, and the gate compares the two |
| D-16 | OR-Tools is pinned to exactly 9.14.6206 | Release 9.15.6755 called 9 of 956 full-size development queues impossible to solve, though LSM+ had already solved each one, and called one beatable batch optimal. Both faults went away with its presolve step off. Releases 9.12 and 9.14 got the failing queues right. Two of them are kept as tests: run those and the full-size gate before changing the version |
| D-17 | Development and tuning use scenario seed 1 | The study's own seed stays unseen, so tuning cannot leak into the results. Its first four days were used earlier for timing and audit checks only, with no policy comparison |
| D-18 | The solver may spend 5 work units per stage | On the two hardest development days this proved 223 of 240 decisions, against 211 with 1 unit. The limit was chosen on proofs and time alone, without looking at delay |
| D-19 | An impossible solver answer stops the run. Running out of work falls back to LSM+ | A quiet fallback would have hidden the D-16 fault while other false proofs went into the results |
| D-20 | HiGHS, a second solver, checks proofs in the tests only | It shares no code with OR-Tools, and enumeration cannot reach full-size queues |

## Made during Phase 4

The owner confirmed D-13 on 23 December 2026. D-21 to D-25 were fixed before any pilot day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-13 | Mean payment 1 million, amount spread 1.5, daily shock 0.5 and equity share 10% stand as set in `scenarios/base.toml` | Judgments, not estimates from data. The spread and the shock are varied in the study |
| D-21 | Bank tail is worked out within each day: the mean D of that day's worst tenth of banks, rounded up | The day is the unit of analysis, so the interval needs one figure per day |
| D-22 | A payment is passed when a newer one from its bank settles at an earlier decision. Payments settled together do not pass each other | Only an earlier settlement delays anyone |
| D-23 | Concentrated reserves follow size^1.5, more and less concentrated banks follow rank^-1.5 and rank^-0.5, and larger shocks double the log spread | The spec names these cases without numbers |
| D-24 | Late arrivals make the arrival rate rise in a straight line from zero, so half the payments come in the last 29% of the day | One simple case of late inflows |
| D-25 | Two more variants change the amount spread to 1.0 and 2.0 | Agreed with the owner alongside D-13. A few very large payments could drive the result |
| D-26 | The evaluation uses days 1000 to 1199 for the base case, and the first 100 of them for each variant | From the pilot, 200 days should give about ±1.4 points on the primary result and 100 days about ±2.0, against a goal of ±2.5. The spec's 200-day minimum is applied to the base case, the only one that tests the hypothesis. Fewer variant days make it practical to repeat the entire run |
| D-27 | Target D for the lowest-budget table is 0.48 | LSM+ averaged 0.474 in the pilot, rounded up. The table then shows the reserves each policy needs to match LSM+ in the base case |

D-26 and D-27 were fixed after the pilot and committed before any evaluation day was run.

## Made during Phase 5

The owner approved [the plan](PLAN_SIMPLE_RULE.md) on 23 December 2026. Both entries were committed
before any test day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-28 | The simple rule tested against NEXUS is "best-placed receiver", with swaps | Lowest mean delay of the four versions on 40 development days: 0.439, against 0.470 to 0.481. Leaving out its swaps gave 0.437, within noise. The plan limits the choice to the versions with swaps, so the choice stands ([figures](../results/choice/summary.md)) |
| D-29 | The test keeps 200 days | On the development days the cut varied little enough that 200 days should give about ±0.9 points, against a goal of ±2.5 |

## Made during Phase 6

The owner approved [the plan](PLAN_BANK_REACTION.md) on 24 December 2026. D-30 and D-31 were fixed
before NEXUS was tried with chosen reserves.

| ID | Decision | Why |
| --- | --- | --- |
| D-30 | The search ignores savings under 0.5%, half the tolerance | On 40 days a measured saving has a standard error of about 0.5 to 1.2 points. Chasing less than that is chasing noise. It also means settled levels are approximate, so runs from two starting points and the check on the test days matter |
| D-31 | One bank of each group makes the trial moves each day, and they take turns | Trying every bank would take about seven times as long. Costs are divided by what the bank expects to send, so each bank counts equally |

D-32 to D-35 were fixed after the search and committed before any test day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-32 | The price of reserves is 0.85 | Of the prices tried it brings LSM+ nearest to 4% in total: 3.42% from one start and 3.92% from the other. It is the highest of the six, but 0.8 gives 4.6% from both starts, and a rough earlier trial at 1.0 gave 2.4 to 3.1% ([figures](../results/reaction-search/summary.md)) |
| D-33 | Two settled outcomes are tested for each policy, as listed in `scenarios/reaction.toml` | No policy ended in the same place from both starts, so the conclusion must hold for all four pairings of the simple rule and NEXUS |
| D-34 | The test keeps 200 days | On the development days the cut varied little enough that 200 days should give about ±1 point, against a goal of ±2.5 |
| D-35 | NEXUS is not searched again at half and double the price, or with an extra day for unpaid payments | The search, test and repeat take about 10.5 hours. Those six searches would add about as much again and pass the 12-hour limit |

## Made during Phase 7

The owner approved [the plan](PLAN_REACTION_RETEST.md) on 24 December 2026. This was fixed after the
search and committed before any test day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-36 | Two settled outcomes are tested for each policy, as listed in `scenarios/retest.toml` | The simple rule and LSM+ settled from both starts, but in different places ([figures](../results/reaction-retest/search.md)). NEXUS keeps the first test's levels, as the plan says |
| D-37 | The second test may take about 13 hours in all, with a full repeat | The owner allowed it when the search showed that the plan's 12 hours would be passed |

## Made during Phase 8

The owner approved [the plan](PLAN_HOLD_BACK.md) on 25 December 2026. These were fixed before any long run.

| ID | Decision | Why |
| --- | --- | --- |
| D-38 | The search ignores savings under 1.5%, half the 3% limit | The same proportion as D-30 |
| D-39 | Urgency is a whole number from 0 to 999, and a bank holds payments under the matching cut-off | Costs then add up exactly, so a repeat can match digit for digit. A bank that chooses 25% holds about a quarter of its payments, not exactly a quarter |
| D-40 | Development days are 5000 onwards with seed 1, and test days 7000 onwards with the base seed | Neither set has been used before |
| D-41 | The work is in two modules, not one | The report can then change without making saved runs invalid |
| D-42 | Test both of NEXUS's settled outcomes and the simple rule's one, frozen in `scenarios/holding.toml` | The [search](../results/holding/search.md) ended there, and the plan says to test every outcome |
| D-43 | Check NEXUS on 200 days, and allow about 19 hours. Approved by the owner on 25 December 2026 | Two moves would be uncertain by more than 3 points, but both cost the bank far more than they save. By a rough estimate, 400 days would cut the chance of an unlucky failure from 1 in 20 to 1 in 40, for 9 more hours |

## Made during Phase 9

The owner approved [the plan](PLAN_REAL_DATA.md) on 26 December 2026. All of these were committed before any test
day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-44 | Receivers are drawn so that each bank receives the share it sends. Approved by the owner on 26 December 2026 | A check failed: the four largest banks sent 73.8% of value, against a minimum of 74%. A bank cannot pay itself, so drawing receivers by size gave the largest too little to receive, and balancing then cut what they sent. After the change they send 75.6% and all nine checks pass. Apart from the plan's rough trial, no policies had been compared |
| D-45 | Chart values are read from the lines inside the PDF files, not by eye | It reproduces the figures in the text: 24.5% of value submitted by 08:00, where the text says about 24% |
| D-46 | A day's number of payments varies, with a log spread of 0.125 | Together with the luck of the largest payments, this gives the published 13.5% change in total value from day to day |
| D-47 | Balancing tries payments in random order and reverses one only if that brings its two banks closer to balance. It stops once net payers owe 3% | The plan sets the goal but not the method. This changes only who pays whom |
| D-48 | The simple rule is "best-placed receiver" again | Lowest mean delay of the four versions on 40 [development days](../results/chaps-development/summary.md): 0.0744, against 0.0754 to 0.0768 |
| D-49 | The test keeps 200 days | The exploratory trial suggested an interval of about ±1 point on 40 days, against a goal of ±2.5 |

## Made during Phase 10

The owner approved [the plan](PLAN_WHAT_LIMITS.md) on 27 December 2026. All of these were committed before any test
day was run.

| ID | Decision | Why |
| --- | --- | --- |
| D-50 | The taper is exp(−size/£500m) | One setting that brings the shares of value over £100m, £250m and £500m to 48%, 27% and 12% on 200 [development days](../results/limits-development/summary.md), against 51%, 28% and 11% in real payments |
| D-51 | On simple and mixed days, pieces are as large against the mean payment as on CHAPS-like days | Amounts there have no real scale, so £100m means nothing by itself. It is about 1.7 mean payments |
| D-52 | The lowest delay reported is the one proved from the solver's prices, not the one it reached | Any prices give a true limit, so an error in the solver could only make the limit too low. A gap over a millionth stops the run |
| D-53 | NEXUS with £50m pieces runs on 30 of the 200 days, and the map on 15 days, not 30 | One such day takes the solver over two minutes, and a few of the map's settings take as long. This keeps the whole phase within 14 hours. Neither enters a test |
| D-54 | The simple rule is "best-placed receiver" again | Lowest mean delay of the four on 40 development days: 0.0243, against 0.0244 for each of the others. They are nearly tied |
| D-55 | Part B keeps 200 days, and Part C 50 | On 20 development days the interval for splitting was about ±3 points, so 200 days should give about ±1 |
| D-56 | Mixed days stand as built | On 160 further development days each, NEXUS cut delay by 15.1% (14.0 to 16.3) on all-simple mixed days and by 15.4% (14.3 to 16.6) on the original simple days, both deciding every 2 minutes. An earlier comparison on 20 and 40 days had looked different (20.8% and 13.6%) |

Made while the test was running:

| ID | Decision | Why |
| --- | --- | --- |
| D-57 | The limit on running time rises from 14 hours to 20, with the owner's approval on 27 December 2026 | The mixtures take about seven hours, not the three or four expected. The extra time is only for repeating every row; no setting changed. Later that day the owner allowed the repeats to pass 20 hours if they need to. All the long runs together took about 22 hours |

## Made during Phase 11

The owner approved [the plan](PLAN_CREDIT.md) on 28 December 2026. All of these were committed before any test day was
run.

| ID | Decision | Why |
| --- | --- | --- |
| D-58 | A loan and the payment it is for are made together or not at all | Borrowed money can then never sit idle or pay for something else |
| D-59 | A bank borrows only for a payment it cannot already cover, smallest first, and money its queue needs is not repaid until the last hour | The simplest rule that works. In the trial, four orders of borrowing gave the same cuts in delay, to within 0.1 points |
| D-60 | Lending banks keep what their own queue needs, and those with the most idle money lend first | They would otherwise delay their own payments |
| D-61 | The test uses 400 CHAPS-like days, not the plan's 200 | On 20 [development days](../results/credit-development/summary.md) the avoidable share of credit was 27% (18 to 38), close to the 25% bar. More days make a clear answer likelier either way. The bar does not move, and the time stays within the limit |
| D-62 | The least credit reported is the one proved from the solver's prices | As D-52. Any prices give a true limit |

## Made during Phase 12

The owner approved [the plan](PLAN_COLLATERAL.md) on 28 December 2026. All of these were committed before any test day was
run.

| ID | Decision | Why |
| --- | --- | --- |
| D-63 | Pledged bonds stay on the bank's own books, marked as pledged | It is how banks account for bonds they will buy back, and it keeps every claim in one place |
| D-64 | Bonds count as set aside from when they are sent until they are back, and are of no use while they move | Otherwise a slow transfer would look cheaper than it is |
| D-65 | A bank sends just enough bonds to back the payments it wants to borrow for, smallest first, and none that would arrive in the last hour | The simplest rule that works. It uses the borrowing order of D-59 |
| D-66 | Bonds carry a haircut of 3.5%, the Bank of England's for UK government bonds of 5 to 10 years | One published figure. It scales every arrangement alike |
| D-67 | Nine limits with everything pledged at the start, not the plan's five | Test 1 reads between them along straight lines, which overstates the saving a little. Closer limits reduce that |
| D-68 | The test uses 400 CHAPS-like days, with the bars unchanged | As planned. On 20 [development days](../results/collateral-development/summary.md) the last step was worth 7.1% (6.0 to 8.8), close to its 5% bar |

## Made during Phase 13

The owner approved [the plan](PLAN_SECURITIES.md) on 28 December 2026. All of these were committed before any test day was
run.

| ID | Decision | Why |
| --- | --- | --- |
| D-69 | Bond trades have a ledger of their own, which shares only the journal with the payment ledger | Earlier phases cannot be disturbed, and a trade is not a payment |
| D-70 | A trade's bonds, its money and any loan for it are posted in one record | Delivery versus payment then holds by construction, and the journal shows it |
| D-71 | Participants hold money at the central bank directly, not through settlement banks | Simpler. It leaves out any offsetting inside a settlement bank |
| D-72 | Dealers cover each hour's position with trades of at most £25m | An assumption the plan left open. Without covering, half of the value never settles whatever the method, so it is varied |
| D-73 | The Debt Management Office's figure for trades with professionals is halved | Both dealers report a trade between them |
| D-74 | No trade is larger than £1bn. A variation allows £5bn | Without any limit a few trades would be larger than any dealer could settle. On 10 development days the higher limit changed no finding |
| D-75 | Clients can always pay and deliver, whatever the order of settlement | In the planning trial some could not, which is why offsetting still seemed worth 6% with credit. On [development days](../results/securities-development/summary.md) it is worth nothing |
| D-76 | Variations run on 100 of the 400 days | They are described and not tested |

## Made during Phase 17

The owner approved [the plan](PLAN_CONTAGION.md) on 29 December 2026. All of these were committed before any test day was
run.

| ID | Decision | Why |
| --- | --- | --- |
| D-77 | A loan that is above the limit after credit stops or a haircut rises stands, but may not grow. What is repaid cannot be borrowed again while credit is off | One rule covers both shocks, and changes nothing on days without one |
| D-78 | When someone fails, its unsettled trades are cancelled and leave nothing on the books. Its money, bonds and loan stay where they are | The ledger records what moved. What others lose by replacing a trade depends on later prices, so the study works it out |
| D-79 | After a failure nobody trades with the failed dealer. The others cover their positions each hour as if the lost trades had settled | The harsher case that the plan chose. Replacing the lost trades is a variation |
| D-80 | Replacements are with clients, who can always pay and deliver, and come at least a second after the failure | As in D-75, so that damage never comes from clients left short |
| D-81 | Trades that others had sold to a failed dealer are netted within a bond and not between bonds | It overstates losses slightly. Whether bonds may be netted depends on contracts |
| D-82 | Test 1 measures only waiting after the shock, over all trades that are not cancelled | Everything before the shock is the same as without it |
| D-83 | Variations run on 100 of the 400 days | They are described and not tested |
