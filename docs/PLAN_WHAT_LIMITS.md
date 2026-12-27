# Plan: when is an optimizer worth having, and what limits settlement when it is not?

**Approved by the owner on 27 December 2026 as Phase 10, with the recommended choices.** Choices made along the way
are D-50 and later in [DECISIONS.md](DECISIONS.md). Terms and metrics are defined in [SPEC.md](SPEC.md). "The simple rule" is the one chosen in Phases 5 and 9.

## Question

NEXUS cut delay by 16.5% against the simple rule on simple days, and by 0.7% on CHAPS-like days. This phase asks:

1. **Which differences between the two kinds of day remove the gain?**
2. **How much of the remaining delay could any method of choosing payments remove,** and how much needs
   something else: splitting payments, or more or better-placed money?

**Why this comes first.** Later phases would add credit, collateral and securities. If better choosing has little
left to give, they should compare ways of supplying money, not ways of choosing payments. The second question can
settle that, because a limit applies to every method, including ones nobody has tried.

## What I found while planning

These are exploratory, from throwaway code on days no phase uses. They shaped this plan and cannot count as
results.

**1. Phase 9's largest payments were too large.** I have since found published figures from real CHAPS payments on
four days in 2008–09 [1, p. 16]:

| Share of value in payments over | Real, four days | Phase 9's days | With a taper (below) |
| --- | --- | --- | --- |
| £100m | 49% to 55% | 66% | 48% |
| £250m | 24% to 32% | 52% | 27% |
| £500m | 8% to 15% | 41% | 12% |

The real shares may be slightly low, because the paper leaves out payments by the Bank of England and to and from
CLS, a currency settlement system. They are also 17 years older than our other size figures. Neither seems enough
to explain 41% against 8–15%. Phase 9's verdict probably stands: on 20 days with the taper, NEXUS cut delay by 0.6%
(0.1 to 1.3).

**2. Giant payments are probably not why the gain vanished.** RESULTS.md calls them a likely reason. I tried 32
mixtures of the two kinds of day, four days each. Going from simple to CHAPS-like, one feature at a time and
averaged over the others, changed NEXUS's cut by roughly:

| Feature | Change in the cut, points |
| --- | --- |
| Reserves, 4% to about 6.8% of the value simulated | −4.6 |
| Banks' payments in and out nearly balanced | −3.5 |
| CHAPS's 14 banks, not V1's 20 | −2.6 |
| Number of payments | −0.4 |
| Arrival times | +0.6 |
| Payment sizes | **+2.2** |

Several pairs of features matter about as much as single ones, so no one cause explains it. Four days per mixture
is too few to trust any one figure, and the sizes were Phase 9's.

**3. A quarter of the value on simple days could never settle.** Net payers there owe about 27% of the day's
value, and reserves cover little of it. About 25% must stay unpaid under any policy. On the four real days net payers
owed 1.6% to 3.1% [1, p. 15]. So the 16.5% was earned in a system much shorter of money than CHAPS. The same
figures support Phase 9's 3%, which was a guess.

**4. There is room below the simple rule, but on CHAPS-like days not for a better choice.** Average delay on 20 days
of each kind, with Phase 9's sizes:

| | Simple days | CHAPS-like days |
| --- | --- | --- |
| Simple rule | 0.447 | 0.072 |
| NEXUS | 0.382 | 0.072 |
| Simple rule, payments split into pieces of about £100m | 0.354 | 0.049 |
| NEXUS, payments split the same way | 0.320 | 0.049 |
| **Lowest possible,** with perfect foresight and payments split at will | 0.291 | 0.046 |
| The same, with the same total reserves placed ideally among banks | 0.244 | 0.018 |

On CHAPS-like days, splitting cut delay by about 32% with no solver, and left NEXUS nothing to add. Looking ahead
could then save only a few per cent more. Where the money sits mattered most of all. I have not tried splitting
with the taper.

**5. A policy that switches between methods has almost nothing to win.** On Phase 9's saved results, picking the
better of the simple rule and NEXUS each day with hindsight beats NEXUS alone by 0.2% to 0.7%. In Phase 5 it wins
nothing.

## Competing explanations

| Explanation | Testable now? | How |
| --- | --- | --- |
| Too little money | Yes | Reserves, in the experiment and the map |
| Money in the wrong banks | Partly | Ideal placement gives the most that moving it could save. Lending between banks needs Phase 11 |
| Very large payments | Yes | Change sizes, and separately split payments while keeping everything else |
| Banks owe more than they receive | Yes | Balance, in the experiment and the map |
| Bank sizes and number of banks | Yes | In the experiment, as one feature |
| Time between decisions | Already answered | In V1, going from 1 to 30 minutes moved the cut only from 14.7% to 16.0% |
| A strong simple rule | Yes | Compare the rule with the lowest possible delay, not only with NEXUS |
| NEXUS looks at one decision at a time | Partly | With splitting, compare the best choice at each decision with perfect foresight. For whole payments we get only a limit |
| Banks react, borrow or lend | No | Needs Phase 11 |

## What others have found

| Source | Finding | What it leaves open |
| --- | --- | --- |
| Denbee and Norman, 2010 [1] | On real CHAPS payments, splitting shortens queues. With no offsetting, pieces of £100m cut queues by 47% at high liquidity (p. 21) | Whether splitting still helps when offsetting runs. They expect so and say it "would need to be demonstrated" (p. 30) |
| Beyeler and others, 2006 [2] | At low liquidity queues build up across the whole network. A small flow through a lending market relieves much of it (p. 13) | All payments are the same size (p. 2), and no method of choosing is compared |
| Garratt and others, 2025 (in [RESEARCH.md](RESEARCH.md)) | Usual queue methods are fast but not the best possible | How much that costs on realistic days |
| Owen and Prieur, 2017 [3] | Shapley values divide a total among inputs, sharing each joint effect equally (section 3) | A method, not a finding about payments |

Splitting is already practised: Switzerland asks banks to split payments above 100 million francs, and CHAPS had no
such rule in 2010 [1, pp. 9–10]. **What this adds** is splitting, offsetting and exact choice compared together,
beside the lowest delay possible. I found no earlier study that does this, but my search was short. I could not open
the Bank of Finland's or the Bank of Canada's papers on the subject.

## The experiment

### Part A: correct the CHAPS-like days

Large payments become rarer by a smooth taper, exp(−size/£500m), with the curve refitted to the same mean and median.
Everything else in Phase 9 stays, and its results stay as published. **Two of Phase 9's checks change, and I know it
in advance:**

- Payments of £1m or less come to about 91%, below the accepted 92%. Payments under £10m are not simulated, so this
  affects no result.
- The average wait is about 8 minutes per £, not about 27. The 27 came from a chart of queues that include waiting by
  choice. The 2010 paper's simulations on real payments give about 1.5 to 17 minutes, depending on liquidity
  [1, p. 21]. I would report this figure and not use it as a pass mark.

### Part B: what limits settlement

Every row of the table in finding 4, plus LSM+, on simple days and corrected CHAPS-like days. Splitting at £100m is
the main case, with £50m and £250m beside it. All pieces join the queue at once, and a piece paid counts as
paid.

The lowest possible delay comes from a linear program: a calculation of the best money flows between banks over the
whole day. It knows every payment in advance and may split them freely, so **no policy deciding at these times can beat it.**
A policy may be unable to reach it, so a gap to it is room at most, not a promise.

### Part C: what removes the gain

All 64 mixtures of six features, each set to its simple or CHAPS-like level: sizes, banks, reserves, balance, arrival
times and number of payments. The same random days are used throughout. Because features are set by design, not
observed, differences between mixtures are caused by them, within this model.

Each feature's share of the fall from simple to CHAPS-like days is its Shapley value: its effect averaged over every
order in which the six could be changed. That avoids crediting whichever was changed first.

### Part D: a map

NEXUS's cut and the room below the simple rule, for five levels of reserves (2% to 12%) by five levels of what net payers
owe (1.5% to 25%), with corrected sizes. It is a guide for the reader. Nothing is concluded from it.

## Steps and time

| Step | Days | Time, four cores |
| --- | --- | --- |
| 1. Build and test | None | No long runs |
| 2. Develop: check the days, choose the simple rule again, measure variation | 40 to 200 new development days | 1 hour |
| 3. Freeze settings and numbers of days, and commit | None | Minutes |
| 4. Parts A and B | 200 new days of each kind | 2 hours |
| 5. Part C | 50 new days × 64 mixtures | 2 to 3 hours |
| 6. Part D | 30 of those days × 25 settings | Half an hour |
| 7. Repeat steps 4 to 6 from scratch | The same days | 5 hours |

**About 11 hours of running in all,** scaled up from the trial. I would stop and ask before passing 14. Step 4 is
reported before step 5 starts, so you can stop there.

## How it will be judged

Three tests, on new days. Intervals come from resampling whole days, and are widened from 95% to 98.3% so that the
chance of any false finding among the three stays near 5%.

| Test | Finding if the interval is | Otherwise |
| --- | --- | --- |
| **1. NEXUS on corrected CHAPS-like days,** against the simple rule | Within ±5%: no material gain, as in Phase 9. Above 5%, with the bank-tail guardrail held: Phase 9's verdict is overturned | Inconclusive |
| **2. Splitting at £100m on those days,** under the simple rule | Above 5%: splitting helps even with offsetting. Within ±5%: it does not | Inconclusive |
| **3. What removes the gain** (Part C) | For each feature, a share beyond ±2.5 points is material. The six intervals are widened together | No material effect shown |

The guardrail applies to test 2 as well. Beside each cut I report minutes per £, because a large percentage of a small
wait can be worth little. I also report the extra reserves the simple rule would need to match each gain.

**The broader hypothesis can fail here.** It says that money and its placement matter more than the method of
choosing. On corrected CHAPS-like days it is contradicted if NEXUS closes more than half of the gap between the
simple rule and the lowest possible delay.

**What I expect:** no material gain for NEXUS, a clear gain from splitting, and reserves and balance as the largest
shares in Part C. I am least sure of Part C.

## Changes to the code

Two modules in `src/study/` (days and limits, then the study itself), a file in `scenarios/` and tests. The ledger,
engine, NEXUS and the simple rule do not change. `highspy`, which solves the linear program, moves from a test tool to
a study tool. No other dependency.

## Gate 10

| Condition | Evidence required |
| --- | --- |
| The days are right | Corrected days match the real tail shares, all four days together (51%, 28% and 11%), within 5 points and Phase 9's other checks, apart from the two above. The all-simple and all-CHAPS-like mixtures agree with separate runs of the existing generators |
| The limit is right | Hand-worked cases. On small random days, every possible schedule of whole payments is listed and none beats it. A second solver agrees. Each solution carries a proof, checked by separate code |
| Splitting is right | Pieces add up exactly, keep their bank, time and total, and a very high threshold changes nothing |
| The shares are right | They add up to the whole difference, and match made-up cases with known answers |
| Earlier phases are undisturbed | All tests pass, and samples of every earlier phase still reproduce |
| The finding is reproducible and reported | Step 7 matches in every row. Results are recomputed by separate code, and reported whatever they show |

As before, faults are planted in copies of the new code and the tests must catch each one.

## Choices the owner approved

The owner approved the recommended choice in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| 1. Scope | This narrower question | All 14 features and 12 indicators. Far more running, and most are already answered or cannot matter here |
| 2. CHAPS-like days | Correct the largest payments as in Part A, and add a dated note to RESULTS.md on the tail, the giant-payment explanation and the simple days' shortage of money | Keep Phase 9's sizes, which are known to be too large |
| 3. Splitting | Include it | Leave it out. We would then lose the only direct test of payment size |
| 4. Adaptive policy and machine learning (10.3, 10.4) | Drop both. Finding 5 leaves switching little to win, and features set by design need no model to separate them | Build them anyway |
| 5. Running time | Up to 14 hours | Skip Part D, saving about 1 hour |

## Changes I suggest to the roadmap

| Item | Suggestion | Why |
| --- | --- | --- |
| 10.1 | Drop decision frequency, solver limits, urgency and the cut-off for small payments | V1 answered the first. The solver proved at least 99% of Phase 9's decisions best. Neither policy sees urgency. Phase 9 tried a lower cut-off, with the same answer |
| 10.2 | Keep only what net payers owe, the share that cannot be funded, reserves and tail shares | The rest mostly restate these, or barely vary among 14 banks |
| 11 | Keep it next. Start with lending between banks, then central bank credit | Finding 4: placement may matter more than anything NEXUS does |
| 12 | Begin with cash and government securities only | Seven kinds of collateral would add assumptions faster than evidence |
| 13 | Move up beside 12 | Net, gross and instant settlement can be compared without a full repo market |
| 14 | Treat as an engineering demonstration, not a research phase | Its question is whether two programs agree |
| 15, 16 | Postpone, and restate the question | A simulation cannot find that tokenization adds value if its benefits are put in as assumptions |
| 17 | Postpone until 11 and 12 | Contagion needs their balance sheets |
| 18 | Postpone, and remove reinforcement learning | Phases 6 to 8 show that even simple reactions are slow to settle |
| 19 | Fold into 11, 12 and 17 | Each policy is a setting in one of them |
| 20 | Postpone. At most, a small viewer of saved results | It adds no evidence |
| Six papers | Aim for two: this question, then money and collateral | The other four depend on phases that may not happen |

## What this cannot show

- **How real CHAPS would respond.** The days are simulated, from figures of different years.
- **Whether splitting is wise.** It raises legal questions if a bank fails with a payment half made [1, p. 4], and some
  banks may need more money. Banks may also change what they do.
- **What lending or credit would achieve.** Ideal placement uses perfect foresight and ignores cost and risk.
- **The best whole-payment schedule.** Between NEXUS and the lowest possible delay, some of the gap cannot be closed
  without splitting. Part B shows how much splitting closes, not the exact limit without it.

## Sources

Read on 27 December 2026.

1. [Denbee and Norman, 2010](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/the-impact-of-payment-splitting-on-liquidity-requirements-in-rtgs.pdf), Bank of England Working Paper 404
2. [Beyeler, Glass, Bech and Soramäki, 2006](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr259.pdf), New York Fed Staff Report 259
3. [Owen and Prieur, 2017](https://arxiv.org/abs/1610.02080)
