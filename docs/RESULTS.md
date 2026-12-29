# Results

**In the base case, NEXUS cut value-weighted delay by 25.7% relative to LSM+ (95% interval 24.6 to
26.9), with the same payments and the same reserves.** The bar was 5%. Delay at the worst-served
tenth of banks fell by 9.5 percentage points (8.7 to 10.3), so the guardrail held. By the rule fixed
in [SPEC.md](SPEC.md) before any result was seen, this is a material improvement.

Against a better simple rule, designed later to challenge it, the cut was 16.5% (15.6 to 17.4). See
[below](#could-a-better-simple-rule-do-as-well).

When banks choose their own reserves, NEXUS cut their total cost by 17% to 19% against that rule. This
came on a [second attempt](#what-if-banks-choose-their-own-reserves), after an inconclusive first test.

When banks can hold payments back, NEXUS still cut delay by 6% or 17%, depending on where they settle. The
lower figure only just [clears the bar](#what-if-banks-hold-payments-back).

**On days built to look like real ones, the advantage almost disappears.** With payment sizes, timing and
reserves taken from published CHAPS figures, NEXUS cut delay by only 0.7% (0.3 to 1.2) against the same simple
rule. The solver is [not worth having there](#does-it-hold-on-payments-shaped-like-real-ones).

**What helps on those days is splitting large payments, not choosing better.** With the largest payments corrected,
NEXUS cut delay by 0.2% and splitting cut it by 14.2%. NEXUS's gain goes away
[mainly because](#what-limits-settlement-then) banks there pay out and receive nearly the same amount.

**Borrowing helps there too.** Letting banks borrow up to a quarter of their opening reserves cut delay by
[15.2%](#what-does-borrowing-during-the-day-buy) (14.5 to 16.0), and NEXUS added nothing to that. But some loans were
often still unpaid at the close.

**Backing those loans takes far less collateral if banks pledge it only when needed.** Even if it takes an hour to
arrive, they set aside [61% less](#does-it-matter-how-fast-collateral-can-move) at their peaks for the same delay. Faster
transfers also cut delay.

**For bond trades, settling one by one works only with credit.** Without it, settling trades together cut delay by
[86.6%](#what-does-settling-bond-trades-one-by-one-cost) (86.1 to 87.1). With automatic credit there was nothing left to gain, and NEXUS
added nothing in either case.

**If that credit stops, settling one by one breaks down, and frequent batches do not.** They cut the delay that follows by
[79.4%](#when-something-breaks-does-fast-settlement-contain-it) (78.0 to 80.5). Settling through the day also contains the failure of
the largest dealer: 0.1% of the value between the others goes unsettled as a result.

All of these figures are for simulated banks and dealers. They do not predict savings in CHAPS or any real system.

Every figure below comes from [`results/evaluation/summary.md`](../results/evaluation/summary.md)
unless it is marked exploratory or another source is named.

## Base case

Averages over 200 simulated days of about 2,000 payments each. Delay runs from 0 (every payment
settles instantly) to 1 (nothing settles).

| Policy | Delay | Delay, worst tenth of banks | Value settled by cutoff | Payments settled by cutoff |
| --- | --- | --- | --- | --- |
| FIFO RTGS | 0.656 | 0.915 | 28.8% | 34.9% |
| FIFO at decision times | 0.658 | 0.916 | 28.8% | 34.9% |
| LSM | 0.610 | 0.894 | 36.3% | 41.9% |
| LSM+ | 0.510 | 0.784 | 46.8% | 79.6% |
| NEXUS | 0.379 | 0.689 | 64.3% | 88.8% |

NEXUS had less delay than LSM+ on all 200 days. The daily cut ranged from 5% to 48%.

## Where the gain comes from

| Step | What it adds | Cut in delay |
| --- | --- | --- |
| FIFO RTGS → FIFO at decision times | Waiting up to 5 minutes for a decision | −0.4% (−0.4 to −0.3), slightly worse |
| → LSM | Posting payments simultaneously | 7.4% (6.3 to 8.5) |
| → LSM+ | Letting payments skip the queue | 16.4% (15.2 to 17.6) |
| → NEXUS | Choosing the best set exactly | 25.7% (24.6 to 26.9) |

The strongest competing explanation was that skipping the queue does the work and an optimizer adds
little. Skipping the queue does help, but exact choice adds more on top.

## Does it hold in other settings?

Only the base case tests the hypothesis. The 18 variants, of 100 days each, are descriptive. The cut
was above 5% in all of them, interval included, and the worst-served banks did better in all of
them.

- **It shrinks as reserves grow:** 31.3% with reserves of 2% of daily value, 24.8% at 4% (on the same
  days) and 14.0% at 12%.
- **It is smallest among the 4%-reserve variants when payment sizes vary most:** 16.4%, against
  32.7% when they vary least.
- **It matches extra reserves:** NEXUS with 2% had less delay (0.418) than LSM+ with 6% (0.439). To
  bring delay to 0.48 or below, the lowest level tested that worked was 2% for NEXUS, 6% for LSM+ and
  8% for the rest. Levels between and below those tested were not tried.

## What it costs

- **The most-overtaken payments are overtaken more.** The worst case in the base days was passed by
  686 newer payments from its own bank, against 509 under LSM+. The worst case was higher under NEXUS
  in every variant too.
- **Being overtaken often is less common overall, but not always.** The share of payments passed 10
  or more times fell from 22.1% to 16.7%. With larger daily shocks it rose, from 28.1% to 31.5%.
- **Some banks and payments lose (exploratory).** Over 40 base days, 3.5% of banks' days had more
  delay than under LSM+, by up to 14 points. No bank was worse off on average. Of all payments, 12%
  settled later and 33% sooner. LSM+ settled 2% that NEXUS left unpaid, and NEXUS settled 11% that
  LSM+ left unpaid.
- **Large payments still wait longest (exploratory).** Every size group gained on average, but the
  largest tenth still had a delay of 0.41 and 63% of them settled, against 0.02 and 99% for the
  smallest tenth.
- **It needs a solver.** 95% of base-case decisions took under 0.5 seconds and the slowest took 11,
  against 0.0004 seconds for LSM+. Decisions are 300 seconds apart.

## How often the choice was proven best

In the base case, 97.8% of decisions were proven to settle the most value possible. Four variants
fell below 95%, so NEXUS there is **time-limited**: it submits the best batch found, not always the
best that exists.

| Variant | Proven |
| --- | --- |
| Decisions every 30 minutes | 63.9% |
| More concentrated banks | 87.4% |
| Decisions every 10 minutes | 92.0% |
| 10 banks | 93.2% |

## Could a better simple rule do as well?

**Not the best of the four tested. NEXUS still cut delay by 16.5% (15.6 to 17.4) against it.** Delay
at the worst-served tenth of banks was 6.5 points lower (5.9 to 7.1). By the same rule as before, with
the same 5% bar, the solver earns its place against these rules. The test followed
[a plan](PLAN_SIMPLE_RULE.md) approved beforehand.

The simple rule still matters. It has no solver, and it closed 47% (44 to 50) of the gap between LSM+
and NEXUS. So nearly half of what NEXUS gains over LSM+ can be had without one.

Averages over 200 new base-case days:

| Policy | Delay | Delay, worst tenth of banks | Value settled | Passed 10+ times | 95% of decisions within |
| --- | --- | --- | --- | --- | --- |
| LSM+ | 0.513 | 0.778 | 46.7% | 22.5% | 0.0004 s |
| Simple rule | 0.447 | 0.742 | 54.9% | 21.9% | 0.007 s |
| NEXUS | 0.374 | 0.678 | 65.2% | 16.6% | 0.44 s |

- **How the rule works.** When a bank is short, it drops the payment whose receiver would have the
  most reserves left. It then adds back the largest that fit, and swaps in larger ones where it can.
- **How it was chosen.** It had the lowest delay of four versions on 40 separate development days. Its
  swap step made no measurable difference there.
- **NEXUS had less delay on all 200 days,** by 1% to 33%. On 6 of them the cut was under 5%.
- **The most-overtaken payment is still worse under NEXUS:** passed by 681 newer ones, against 433
  under the rule.
- **More reserves shrink the advantage.** On V1's days, NEXUS's cut against the rule was 21.7% with
  reserves of 2% of daily value and 6.2% (5.3 to 7.0) with 12%. It stayed above 5%, interval included,
  in all 18 variants. These figures are descriptive, because the rule was chosen on the base case
  alone.
- **V1's main result held up on new days:** NEXUS cut delay by 27.2% (26.1 to 28.3) against LSM+.

This does not show that no simple rule can match NEXUS. All four versions share one design. An earlier
exploratory check of an even simpler rule, LSM+ with the largest payments added back first, cut
delay by only 0.5% (−0.2 to 1.1).

Tables: [test](../results/challenge/summary.md), [V1's days](../results/comparison/summary.md),
[choice of rule](../results/choice/summary.md).

## What if banks choose their own reserves?

**Yes, NEXUS still wins, on the second attempt.** The first test was inconclusive, because the simple
rule's reserve levels failed a check fixed beforehand. The second gave the rule 25 times as many days to
choose its levels and ten times as many to check them. Its levels passed, NEXUS cut banks' total cost by
17% to 19% in all four pairings, and the guardrail held. The bar was 5%.

| Simple rule → NEXUS | First test | Second test |
| --- | --- | --- |
| Cut in total cost, lowest pairing | 14.0% (13.0 to 14.9) | 16.8% (15.8 to 17.9) |
| Cut in total cost, highest pairing | 16.0% (15.0 to 16.9) | 18.9% (17.8 to 20.0) |
| Most a bank saves by moving, simple rule (limit 1%) | **1.21% / 1.18%** | 0.63% / 0.65% |
| Most a bank saves by moving, NEXUS (limit 1%) | 0.31% / 0.34% | 0.25% / 0.76%, averaged over both tests |
| Verdict | Inconclusive | Material improvement |

Here each bank picks its reserves to keep its own cost low: a price for holding them, plus its payments'
waiting time. Levels are "settled" when no bank wants to move. The search began from low and from high
reserves and ended in two places for each policy, so both were tested.

### Second test

The [plan](PLAN_REACTION_RETEST.md) was approved after the first result was known. It kept the question,
price, limit and bar, and used only new days. There will be no third attempt.

| Policy | Reserves, % of daily value | Total cost | Delay | Delay, worst tenth of banks | Most a bank saves by moving (limit 1%) |
| --- | --- | --- | --- | --- | --- |
| LSM+ | 3.10 / 3.92 | 0.296 / 0.284 | 0.535 / 0.497 | 0.813 / 0.795 | 0.31% / 0.37% |
| Simple rule | 2.02 / 2.39 | 0.281 / 0.275 | 0.525 / 0.505 | 0.804 / 0.790 | 0.63% / 0.65% |
| NEXUS | 0.75 / 0.82 | 0.229 / 0.228 | 0.441 / 0.439 | 0.724 / 0.724 | 0.25% / 0.76% |

| NEXUS against the simple rule | Lowest of the four pairings | Highest |
| --- | --- | --- |
| Cut in total cost | 16.8% (15.8 to 17.9) | 18.9% (17.8 to 20.0) |
| Cut in delay | 12.7% (11.5 to 13.9) | 16.3% (15.1 to 17.5) |
| Fall in delay at the worst tenth of banks, points | 6.7 (6.1 to 7.3) | 8.0 (7.4 to 8.7) |

**How firm is it?** The cost result is not close. The check that levels are settled is less clear-cut:

- **One of NEXUS's two outcomes fails on the new days alone,** at 1.20%: the 12 smallest banks would save
  by holding less. It passes at 0.76% (0.09 to 1.42) because the plan, before any new day was run, said to
  average NEXUS's check with the first test's days, and those were already known to pass. The other
  outcome passes on each test's days separately, and NEXUS wins by as much there.
- **The simple rule passes on the average, not beyond doubt.** Its intervals are 0.23% to 1.04% and 0.19%
  to 1.12%.
- **I expected the gap to shrink, and it grew.** With more days to choose from, banks settled on
  lower reserves under the simple rule: 2.02% and 2.39% in total, against 2.47% and 3.12%. Payments then
  waited longer. The days differ as well.

What else it shows:

- **Banks hold about a third to two fifths as much under NEXUS** as under the simple rule. Between a fifth
  and a third of the cost saving is reserves, and the rest is less waiting.
- **All three size groups had lower costs** under NEXUS in every pairing.
- **Against LSM+** the cut in total cost was 19% to 23%.
- **The most-overtaken payment is again worse under NEXUS:** passed by up to 658 newer ones, against 470.

Tables: [test](../results/reaction-retest/summary.md), [search](../results/reaction-retest/search.md).

### First test

This test chose levels on 40 days, then used 200 new days to check them and compare costs
([plan](PLAN_BANK_REACTION.md)).

| Policy | Reserves, % of daily value | Total cost | Delay | Delay, worst tenth of banks | Most a bank saves by moving (limit 1%) |
| --- | --- | --- | --- | --- | --- |
| LSM+ | 3.42 / 3.92 | 0.296 / 0.290 | 0.528 / 0.508 | 0.811 / 0.796 | 0.25% / 0.81% |
| Simple rule | 2.47 / 3.12 | 0.279 / 0.273 | 0.511 / 0.488 | 0.797 / 0.764 | **1.21% / 1.18%** |
| NEXUS | 0.75 / 0.82 | 0.235 / 0.234 | 0.453 / 0.451 | 0.731 / 0.731 | 0.31% / 0.34% |

| NEXUS against the simple rule | Lowest of the four pairings | Highest |
| --- | --- | --- |
| Cut in total cost | 14.0% (13.0 to 14.9) | 16.0% (15.0 to 16.9) |
| Cut in delay | 7.2% (6.1 to 8.2) | 11.7% (10.7 to 12.8) |
| Fall in delay at the worst tenth of banks, points | 3.3 (2.7 to 3.8) | 6.7 (6.0 to 7.3) |

- **Banks hold far less under NEXUS,** about a quarter to a third of what they hold under the simple
  rule. Between a third and a half of the cost saving is reserves, and the rest is less waiting.
- **Less of the gain shows up as speed.** With equal reserves NEXUS cut delay by 16.5%. Here it is 7% to
  12%, because banks spend part of the gain on holding less.
- **All three size groups had lower costs** under NEXUS in every pairing.
- **Against LSM+** the cut in total cost was 19% to 21%, and in delay 11% to 15%.
- **The most-overtaken payment is again worse under NEXUS:** passed by up to 680 newer ones, against 435.

**Why the check failed.** In both of the simple rule's outcomes, one of the three largest banks would
save by holding one level more. The size of that saving is uncertain: 1.21% (0.20 to 2.24) and 1.18%
(0.09 to 2.29). So 200 days cannot say clearly which side of 1% it lies on. The levels were chosen on 40
days, where the measured savings were noisier still.

**Would better levels for the rule change the picture? (Exploratory, designed after the result.)**
Probably not at this price. Of the 36 sets of levels tried for the simple rule on all 40 development
days, even the cheapest for all banks together cost more than NEXUS at its settled levels, which cut it
by 7% (5.3 to 8.5). Banks would not stay at that set by themselves. Settled levels cost more than the
cheapest tried by 8% to 10% under the rule, 9% to 11% under LSM+ and 2% under NEXUS, but only 6 sets were
tried for NEXUS.

**Limits of both tests**

- **One price.** At 0.85, the highest of the six tried, LSM+ settles nearest to V1's 4%. NEXUS was not
  tried at other prices, because that would have passed the 12-hour limit. Lower prices raise reserves,
  and NEXUS's advantage has been smaller where reserves are plentiful.
- **The other checks cover LSM+ and the simple rule only.** Halving the price took reserves to 10% to
  12%, and doubling it to about 1%. At half the price, one of the rule's two searches never settled. With
  half the price, or an extra day's cost for unpaid payments, the largest banks usually reached 16%, the
  top of the range, so those outcomes may understate what they would hold.
- **Banks send every payment at once here.** Holding back is tested [below](#what-if-banks-hold-payments-back).

Tables: [test](../results/reaction/summary.md), [search](../results/reaction-search/summary.md).

## What if banks hold payments back?

**NEXUS still wins, by 6% or by 17%, depending on where banks settle.** Banks do hold payments back, under
both policies, and it makes things slower for everyone. NEXUS does not prevent that. The test followed
[a plan](PLAN_HOLD_BACK.md) approved beforehand.

Here each payment has an urgency. A bank can hold its least urgent payments until the last hour, hoping to
pay them with money it has received by then. Its cost is its payments' waiting time, weighted by value and
urgency and counted from arrival. Reserves stay at 4%. Choices are "settled" when no single bank would
save more than 3% by holding one step more or less.

| Policy | Held back: 3 largest / next 5 / other 12 | Delay | Delay, worst tenth of banks | Value settled | Most a bank saves by moving (limit 3%) |
| --- | --- | --- | --- | --- | --- |
| Simple rule | 50% / 25% / 25% | 0.481 | 0.773 | 62.1% | −0.18% |
| NEXUS, if nobody held at first | 25% / 25% / 25% | 0.397 | 0.703 | 69.0% | −3.42% |
| NEXUS, if everyone held half at first | 50% / 25% / 25% | 0.451 | 0.738 | 69.5% | 0.65% |

A negative saving means that every move would cost the bank more. Delay here is weighted by urgency, so it
does not compare directly with the sections above.

| NEXUS against the simple rule | First outcome | Second outcome | If nobody held back |
| --- | --- | --- | --- |
| Cut in delay (bar 5%) | 17.5% (16.7 to 18.2) | 6.1% (5.6 to 6.6) | 14.6% (13.6 to 15.6) |
| Fall in delay at the worst tenth of banks, points | 7.0 (6.5 to 7.6) | 3.5 (3.1 to 3.9) | 5.3 (4.7 to 5.9) |
| The same cut, with all payments equally urgent | 17.0% (16.5 to 17.5) | 4.6% (4.3 to 5.0) | 14.7% (13.8 to 15.7) |

**How firm is it?** Every choice stayed settled on the new days, with room to spare. The size of the gain is
less certain:

- **The second outcome only just clears the bar.** Its interval starts at 5.6%. On 86 of the 200 days the cut
  was under 5%, and on 2 NEXUS was worse. With every payment counted as equally urgent, which was reported
  beside the main measure and not tested, it falls below the bar.
- **Holding back can remove most of NEXUS's advantage.** In the second outcome banks behave exactly as they
  do under the simple rule, and the cut is 6.1% instead of 14.6%. One likely reason is that holding
  leaves NEXUS fewer payments to choose from for most of the day. That was not tested separately.
- **Which NEXUS outcome would occur is unknown.** The search shows only that each is stable once reached.
  The largest cut needs the three largest banks to hold less than they do under the simple rule.

What else it shows:

- **Holding back is self-defeating.** Compared with the same days when nobody held, delay rose 10.9%
  (9.2 to 12.5) under the simple rule, and 7.2% (6.4 to 8.0) or 21.9% (20.5 to 23.4) under NEXUS. Every
  bank ended up worse off on average, yet none gains noticeably by holding one step less alone.
- **More value settles by the cutoff all the same,** because a rush of payments in the last hour offsets
  well: 62.1% against 56.6% under the simple rule, and 69.0% or 69.5% against 65.6% under NEXUS.
- **Every bank had less delay under NEXUS than under the simple rule,** on average, in both outcomes.

**Limits of this test**

- **Urgency is an assumption,** spread evenly and unrelated to a payment's size.
- **Banks hold in one way only:** a fixed share of the least urgent, all released at the start of the last
  hour. They cannot split payments, choose another hour or react to what others send.
- **Reserves are fixed at 4%.** Banks do not choose reserves and holding together.
- **The search tried two starting points and moves of one step.** Other settled outcomes may exist.

Tables: [test](../results/holding/summary.md), [search](../results/holding/search.md).

## Does it hold on payments shaped like real ones?

**No. The simple rule is good enough there.** On days built from published CHAPS figures, NEXUS cut delay by
0.7% (0.3 to 1.2) against the simple rule. The bar was 5%, and the whole interval lies below it, so by the rule
fixed beforehand there is no material difference. The test followed [a plan](PLAN_REAL_DATA.md) approved
beforehand.

It was not a surprise. A rough trial on 40 separate days, before the plan was written, suggested a cut of about
1%, and the plan says so. The test used tested code and new days.

These are still simulated payments, not real ones. No public record of individual payments was found. The days
match nine published features, among them the mean and median payment, the share of value in large payments, when
value arrives, and how concentrated the banks are. The plan gives the sources.

Averages over 200 new days of about 3,400 payments each:

| Policy | Delay | Delay, worst tenth of banks | Minutes waited per £ | Value settled |
| --- | --- | --- | --- | --- |
| LSM+ | 0.080 | 0.557 | 25.7 | 96.5% |
| Simple rule | 0.075 | 0.553 | 24.1 | 96.6% |
| NEXUS | 0.074 | 0.552 | 23.9 | 96.6% |

- **Beating LSM+ is still possible, and needs no solver.** NEXUS cut delay by 6.5% (5.5 to 7.7) against LSM+. The
  simple rule alone cut it by 5.9% (4.8 to 7.0).
- **NEXUS was not reliably better from day to day.** It had more delay than the simple rule on 47 of the 200
  days.
- **The solver was not the problem.** It proved nearly every decision best, and still gained little.

**Seven variations gave the same answer.** Each changes one setting. Against the simple rule, none comes near the
5% bar:

| Setting | NEXUS against LSM+ | NEXUS against the simple rule |
| --- | --- | --- |
| Main setting | 6.5% (5.5 to 7.7) | 0.7% (0.3 to 1.2) |
| Reserves of 4%, not 6% | 17.7% (16.0 to 19.5) | 2.8% (2.1 to 3.5) |
| Reserves of 9% | 2.8% (1.9 to 3.8) | 0.1% (−0.1 to 0.2) |
| Largest payment £1bn, not £5bn | 3.0% (2.6 to 3.5) | 0.1% (−0.0 to 0.2) |
| Banks closer to balance | 6.4% (5.1 to 7.9) | 0.8% (0.4 to 1.2) |
| Banks not balanced at all | 10.3% (8.9 to 11.7) | 2.0% (1.4 to 2.7) |
| V1's 20 banks | 10.5% (9.2 to 11.9) | 2.3% (1.5 to 3.1) |
| Payments from £3m, not £10m (20 days) | 6.9% (3.7 to 11.2) | 0.2% (−0.3 to 0.6) |

**A likely reason is giant payments.** About 28 a day are larger than everything their sender holds at the start
of the day. They are 12% of the value and cause 62% of the delay under the simple rule. Each must wait for enough
money to arrive, and choosing a better batch hardly helps with that. They are not the whole story: with a £1bn
limit they cause 42% of the delay, and NEXUS gains even less. The test did not isolate which feature of the days
matters most.

**Added on 27 December 2026.** While planning Phase 10 I found
[published figures](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/the-impact-of-payment-splitting-on-liquidity-requirements-in-rtgs.pdf)
from real CHAPS payments on four days in 2008–09, which bear on this test:

- **The largest payments here were too large.** About 41% of value was in payments over £500m, against 8% to 15% on
  those days.
- **What net payers owe, 3%, now has support.** On those days it was 1.6% to 3.1%.
- **V1's simple days were much shorter of money than CHAPS.** Net payers there owe about 27% of the day's value, and
  about 25% can never settle under any policy.

The figures in this section stay as they were measured. Phase 10 repeats the comparison with the sizes corrected,
and tests the explanation above ([plan](PLAN_WHAT_LIMITS.md)). **It found the explanation wrong:** payment sizes
[hardly change NEXUS's gain](#what-removes-nexuss-gain). Giant payments do cause much of the delay, but not its fall.

**Limits of this test**

- **It says nothing certain about the real CHAPS.** Only someone with its data could test that.
- **Two settings are guesses:** the £5bn limit on a payment, and how nearly banks balance over a day. Both are
  varied above.
- **The figures come from different years:** sizes from 2025, bank shares from 2006, reserves and timing from 2012
  to 2014.
- **Payments under £10m are left out,** for speed. They are about 98% of payments and 12% of value.
- **About 3% of value is unpaid at the close.** Real banks would borrow, split a giant payment or arrange an
  offsetting one.
- **Banks do not react.** They hold fixed reserves and send every payment at once.

Tables: [test](../results/chaps/summary.md), [checks and choice of rule](../results/chaps-development/summary.md).

## What limits settlement, then?

Better choosing has little left to give on CHAPS-like days, so this test asked what else holds payments up. It
followed [a plan](PLAN_WHAT_LIMITS.md) approved beforehand, with new days and three tests fixed in advance. The
CHAPS-like days have smaller giant payments than before: 48% of value is in payments over £100m, against 51% in real
payments on four days in 2008–09.

**The answers**

- **NEXUS makes no material difference there:** a cut of 0.2% (0.0 to 0.3) against the simple rule.
- **Splitting large payments does,** and needs no solver: a cut of 14.2% (13.2 to 15.3).
- **NEXUS's gain goes away mainly because banks' payments in and out nearly balance,** and partly because they hold
  more reserves.

### How much each change could save

The cut in delay against the simple rule, on 200 days of each kind:

| Change | CHAPS-like days | Simple days |
| --- | --- | --- |
| NEXUS | 0.2% (0.0 to 0.3) | 15.5% (14.5 to 16.5) |
| Payments over £100m split, simple rule | 14.2% (13.2 to 15.3) | 19.2% (18.0 to 20.4) |
| Payments over £100m split, NEXUS | 14.2% (13.2 to 15.3) | 27.7% (26.4 to 29.0) |
| Best batch at each decision, splitting freely | 16.6% (15.5 to 17.7) | 30.2% (29.0 to 31.5) |
| **Lowest possible,** splitting freely | 17.8% (16.6 to 18.9) | 34.1% (32.8 to 35.4) |
| The same, with the same reserves placed ideally among banks | 84.8% (84.0 to 85.5) | 44.5% (43.3 to 45.8) |

The lowest possible delay assumes that every payment is known in advance. No policy deciding at the same times can
beat it, and perhaps none can reach it.

- **On CHAPS-like days splitting closes 80% of the gap** between the simple rule and the lowest possible delay. NEXUS
  closes 1%. The plan said the broader idea, that money matters more than the method of choosing, would be
  contradicted if NEXUS closed more than half.
- **Splitting helps the worst-off banks too.** Delay at the worst-served tenth fell by 4.1 points (3.6 to 4.6).
- **Without splitting, the simple rule would need about 19% more reserves** to match it.
- **The waits are short.** The average pound waits 7.6 minutes under the simple rule, and 6.5 with splitting.
- **Where the money sits matters most there.** Ideal placement needs perfect foresight, so no
  policy could achieve it. It is a reason to test lending between banks, not evidence that lending works.
- **Smaller pieces add little.** At £50m the cut is 15.4%, and at £250m it is 11.3%.
- **On simple days about 25% of value cannot settle under any policy,** because net payers owe more than they hold.
  On CHAPS-like days it is about 1%.

On simple days, pieces are as large against the average payment as £100m is on CHAPS-like days.

### What removes NEXUS's gain

Simple and CHAPS-like days differ in six features. All 64 mixtures of them were run on the same 50 days. NEXUS's cut
falls from 15.0% with every feature simple to 0.1% with every feature CHAPS-like. Each feature's share of that fall
is its effect averaged over every order of changing the six:

| Feature made CHAPS-like | Change in the cut, points | Finding |
| --- | --- | --- |
| Banks' payments in and out nearly balance | −7.8 (−9.3 to −6.4) | Material |
| Larger reserves | −3.3 (−3.9 to −2.8) | Material |
| How business is spread across banks | −2.4 (−3.6 to −1.3) | Not shown either way |
| Number of payments | −0.6 (−1.6 to 0.3) | Not material |
| Payment sizes | −0.6 (−1.2 to 0.1) | Not material |
| Arrival times | 0.0 (−0.4 to 0.3) | Not material |

A share is material if its whole interval is beyond 2.5 points. The six intervals hold together at 98.3%.

**The features overlap.** With everything else simple, balance alone takes the cut from 15.0% to 11.5%, and reserves
alone take it to 10.6%. Together they take it to 3.1%.

### Where NEXUS could still help

NEXUS's cut on days that are CHAPS-like in everything but reserves and balance, 15 days for each setting:

| Reserves, share of value simulated | Net payers owe up to 1.5% | 3% | 6% | 12% | 25% |
| --- | --- | --- | --- | --- | --- |
| 2% | 3.4% | 7.6% | 15.7% | 14.8% | 13.8% |
| 4% | 0.7% | 1.7% | 6.0% | 11.2% | 11.7% |
| 6% | −1.4% | 1.3% | 1.6% | 7.7% | 9.5% |
| 9% | 0.0% | 0.1% | 0.1% | 3.6% | 8.0% |
| 12% | −0.1% | 0.1% | 0.4% | 2.0% | 6.6% |

**It helps where reserves are very small or some banks pay out much more than they receive.** The CHAPS-like days, at
6.9% and 2.9%, are not in that region. This table is a guide, not a test: many of its intervals are 3 to 8 points
wide.

### Limits of this test

- **Splitting is only simulated.** Real splitting raises legal questions if a bank fails with a payment half made.
  Here a piece paid counts as paid, and banks do not change what they do.
- **The shares depend on the two ends compared.** Other simple days would give other shares.
- **"Balance" joins three settings:** a daily shock to what each bank sends, whether a bank receives on average what
  it sends, and a limit on what net payers owe. The test does not separate them.
- **NEXUS did not always prove its choice best.** Where payments are many and unbalanced it proved 87% to 96%, so its
  cut there may be slightly too low. On the CHAPS-like days it proved nearly all.
- **Two of Phase 9's checks on the days fail, as the plan expected:** payments of £1m or less are 91% of all payments,
  just under the accepted 92%, and the average wait is about 8 minutes, not 27.

Tables: [test](../results/limits/summary.md), [mixtures and map](../results/limits-mix/summary.md),
[development](../results/limits-development/summary.md).

## What does borrowing during the day buy?

Phase 10 left one question open: would letting banks borrow during the day help more than choosing better? This test
followed [a plan](PLAN_CREDIT.md) approved beforehand, on 400 new CHAPS-like days, with three tests fixed in advance.
A bank borrows only for a queued payment it cannot cover, repays as soon as its queue allows, and takes no new loan in
the last hour. A limit of 25% means it can owe up to a quarter of the reserves it started the day with.

**The answers**

| Test | Result (98.3% interval) | Finding |
| --- | --- | --- |
| 1. Borrowing up to 25% from the central bank, against none, simple rule | Delay cut by 15.2% (14.5 to 16.0) | A modest amount of credit helps materially |
| 2. NEXUS with that credit, against the simple rule with it | 0.0% (−0.1 to 0.1) | No material difference |
| 3. Share of the credit in use, at a 100% limit, that perfect planning could have avoided | 26.8% (24.5 to 29.2) | **Inconclusive.** The bar was 25% |

- **Money matters more than method here.** The plan said this idea would be contradicted if NEXUS cut delay by more than
  the credit did. It did not come close.
- **Test 3 did not come out as I expected.** I expected it below 25%, which would have ruled out building forecasts of
  payments or planning payments and loans together. The interval includes the bar, so the test rules them neither in nor
  out. The share is the most any planner could save, with perfect foresight and payments split freely.
- **Splitting takes most of that room.** With payments over £100m split, at most 7.1% (6.6 to 7.6) of credit was
  avoidable. This comparison was planned but is not one of the three tests.

### How much credit, and how much is left unpaid

The simple rule with central bank credit. Shares are of the value simulated:

| Limit | Cut in delay | On loan, average | On loan, peak | Unpaid at the close | Days with a loan unpaid, of 400 |
| --- | --- | --- | --- | --- | --- |
| 10% | 6.4% (6.1 to 6.7) | 0.06% | 0.19% | 0.01% | 145 |
| 25% | 15.2% (14.7 to 15.9) | 0.15% | 0.42% | 0.04% | 284 |
| 50% | 26.8% (25.9 to 27.8) | 0.26% | 0.71% | 0.12% | 358 |
| 100% | 42.3% (41.1 to 43.6) | 0.41% | 1.04% | 0.27% | 386 |
| 200% | 59.6% (58.3 to 60.9) | 0.58% | 1.35% | 0.49% | 397 |

- **The unsolved problem is repayment.** Even at the 25% limit, some loan was unpaid at the close on 284 of 400 days,
  about £139m a day on average. At 100% it was £846m. What a default would then cause is not modeled.
- **Stopping loans earlier helps a lot, at some cost.** At the 100% limit, ending new loans two hours before the close
  instead of one cut the unpaid amount by two-thirds, and the cut in delay fell from 42.3% to 37.4%. At the 25% limit
  the unpaid amount fell by five-sixths, and the cut from 15.2% to 13.2%.
- **Splitting and credit add up.** Splitting alone cut delay by 14.0%, and with credit at 25% by 27.6%. Both together
  leave more unpaid at the close: 0.09%, against 0.04% with credit alone.
- **Who lends hardly matters for delay.** Loans between banks gave the same cuts as central bank credit, to within 0.1
  points. No such market exists in the UK, so this is only a comparison.
- **The worst-off banks gain too.** Delay at the worst-served tenth fell by 1.8 points at the 25% limit and 7.3 at 100%.

### What it costs

**Each pound-hour of credit removed about 1.3 pound-hours of delay,** at every limit from 10% to 200%. So credit pays if an
hour's delay costs a bank more than about three-quarters of an hour's borrowing. Nobody publishes the cost of
delay, so I cannot say whether it does.

At hourly rates [implied by overnight loans](RESEARCH.md) of 0.1 and 1.56 basis points (hundredths of a per cent), credit at
the 25% limit would cost all banks together £0.05m to £0.75m a day, and at 100% £0.14m to £2.1m. That leaves out unpaid
loans.

### Simple days

On 50 simple days, where money is far shorter, NEXUS still helps, but less as credit grows:

| Limit | Cut from credit, simple rule | What NEXUS adds at the same limit |
| --- | --- | --- |
| None | | 15.7% (13.8 to 17.7) |
| 25% | 5.8% (4.4 to 7.3) | 13.4% (11.8 to 15.0) |
| 100% | 20.7% (18.5 to 23.0) | 8.4% (7.0 to 9.9) |

Some loans were unpaid at the close on every one of those days. Net payers there owe more than they hold, so borrowing
mostly moves their shortfall into the evening.

### Limits of this test

- **Banks do not react.** Free credit could change when they send payments or how much they hold.
- **Some credit may be counted already.** The reserves of CHAPS-like banks come from a published figure for all the
  intraday money they used, part of which was probably central bank credit.
- **Backing for the loans is not modeled here.** Real central bank credit needs collateral, which
  [Phase 12](#does-it-matter-how-fast-collateral-can-move) adds. The peak on loan was about 0.4% of
  value at the 25% limit and 1.0% at 100%.
- **One simple way of borrowing was tested.** Test 3 limits what better ones could save, at the 100% limit only.
- **The test used 400 days, not the plan's 200.** I raised it before any test day ran, because practice days put test 3
  close to its bar (D-61).

Tables: [test](../results/credit/summary.md), [development](../results/credit-development/summary.md).

## Does it matter how fast collateral can move?

Phase 11 assumed that every loan was backed. This test asked what the backing takes, and followed
[a plan](PLAN_COLLATERAL.md) approved beforehand, on 400 new CHAPS-like days with three tests fixed in advance. Banks back
central bank loans with government bonds, worth 3.5% less than their price for this purpose (the haircut). A bank may
owe up to 100% of its opening reserves. Bonds are "set aside" from when they are sent until they are back.

**The answers**

| Test | Result (98.3% interval) | Finding |
| --- | --- | --- |
| 1. Bonds set aside at banks' peaks, if sent only when needed and an hour on the way, against pledging at the start for the same delay | 61.2% less (59.0 to 63.2) | Pledging when needed saves collateral materially |
| 2. Moving bonds at once, against one hour | Delay cut by 18.8% (17.8 to 19.8) | Speed matters |
| 3. Moving bonds at once, against ten minutes | Delay cut by 7.3% (6.8 to 7.8) | Being instant is worth something |

- **For collateral, most of the gain comes from pledging when needed, not from speed.** The saving is 61% with a one-hour
  transfer and 77% with an instant one.
- **For delay, speed matters all the way down.** That instant transfer is what matters would have been contradicted if
  test 3 had come within 5%. It was not.
- **The last step is still small in time.** The average pound waits 4.4 minutes with instant transfers, 4.8 with ten-minute
  ones and 5.4 with one-hour ones. So the step from ten minutes to none is worth about 20 seconds. Without credit it waits 7.7.
- **The transfer times are assumptions.** I found no published figure for how long a real transfer takes. An hour stands
  for conventional transfers, ten minutes for one central manager, and none for instant tokenized ones. The table lets
  anyone read off their own figure. It says nothing about whether tokenized systems are that fast.

### The value of each step in speed

| Time for bonds to move | Cut in delay, against no credit | Less set aside at banks' peaks, for the same delay | Delay that instant transfer would cut |
| --- | --- | --- | --- |
| At once | 42.9% (41.6 to 44.1) | 76.8% (76.0 to 77.6) | |
| 2 minutes | 41.5% | 75.6% | 2.3% (2.2 to 2.5) |
| 10 minutes | 38.4% | 72.3% | 7.3% (6.9 to 7.7) |
| 30 minutes | 34.0% | 66.9% | 13.4% (12.8 to 14.0) |
| 1 hour | 29.6% (28.6 to 30.7) | 61.2% (59.4 to 62.9) | 18.8% (18.0 to 19.6) |
| 2 hours | 22.8% | 49.4% | 26.0% (24.9 to 27.0) |
| 4 hours | 13.0% | 19.5% (13.9 to 24.9) | 34.3% (33.1 to 35.5) |

- **In pounds,** banks set aside £5.4bn at their peaks with instant transfers, against £23.1bn if they pledge for the full
  limit at the start. Both give the same delay.
- **Pledging some at the start makes up for part of the wait.** With a quarter pledged at the start, a one-hour transfer
  cuts delay by 33.5%, not 29.6%, but peaks rise to £8.8bn.
- **Taking bonds back early backfires unless they move at once.** With a one-hour transfer it brings the cut in delay down
  from 29.6% to 15.9%, because banks soon need the bonds again.
- **At a 25% limit speed matters less.** The cut is 15.9% with instant transfers, 13.3% with ten minutes and 10.3% with an
  hour.
- **Splitting payments over £100m still helps,** and by more when bonds are slow. It takes the cut with a one-hour transfer
  from 29.6% to 42.5%, about what instant transfers achieve without splitting.

### The lender's risk

What the central bank would lose if the bank worst for it failed at the close and its bonds then sold for less,
averaged over all days:

| How bonds are pledged, limit 100% | Prices fall 5% | 10% | 20% |
| --- | --- | --- | --- |
| All at the start | £0m | £3m | £21m |
| When needed, at once, kept until the close | £0m | £3m | £22m |
| When needed, in an hour, kept until the close | £0m | £2m | £17m |
| When needed, at once, taken back when not needed | £10m | £42m | £106m |

**Pledging when needed does not raise this risk if the bonds stay until the close.** Taking them back early does, because
no spare bonds are left to cover a fall in prices. The averages hide bad days: with everything pledged at the start, the
worst day's loss in a 20% fall was £565m. As in Phase 11, about 0.3% of value was still on loan at the close.

### Simple days

On 50 simple days a limit of 100% cut delay by 18.9% with instant transfers, 17.8% with ten minutes and 16.0% with an hour.

### Limits of this test

- **The saving may be worth little in pounds.** One [study of CHAPS](RESEARCH.md) says that pledging for part of a day was
  probably no cheaper than for all of it. What freed bonds are worth depends on their other uses, which are not modeled.
- **A bank that planned ahead would need less speed.** One that knew its needs an hour early could do as well with a slow
  transfer. So the value of speed here is also a guide to the value of forecasting.
- **Only one kind of asset and one use.** The Bank of England accepts only its top grade of securities for loans within
  the day, so there was nothing for a cleverer allocation to choose.
- **Test 1 reads between nine limits along straight lines,** which overstates the saving slightly.
- **Banks do not react,** and prices do not move during the day.

Tables: [test](../results/collateral/summary.md), [development](../results/collateral-development/summary.md).

## What does settling bond trades one by one cost?

Instant settlement of each trade gives up the offsetting that batches allow. This test asked what that costs and what makes
up for it. It followed [a plan](PLAN_SECURITIES.md) approved beforehand, on 400 new days with three tests fixed in advance.
Each day has about 11,200 trades in UK government bonds, worth £80bn, between 19 dealers and 168 clients. The size of the
market comes from published figures. Bonds and money change hands together or not at all.

**The answers**

| Test | Cut in delay (98.3% interval) | Finding |
| --- | --- | --- |
| 1. Settling together every 2 minutes, against one by one, no credit | 86.6% (86.1 to 87.1) | Offsetting matters |
| 2. The same, with automatic credit | −2.5% (−2.8 to −2.1) | Credit makes up for losing the offsetting |
| 3. NEXUS against the simple rule, every 10 minutes, no credit | 0.2% (0.1 to 0.2) | No material gain |

In test 1, delay at the worst-served tenth of dealers also fell, by 47.7 points (46.3 to 49.0).

- **Settling one by one needs either offsetting or credit, and does badly with neither.** Without both, 18.8% of value is
  still unsettled at the close. With either, almost everything settles. This holds only [while the credit
  lasts](#when-something-breaks-does-fast-settlement-contain-it).
- **The two do the same job.** Settling together alone gets 99.2% of what both achieve. Credit alone gets 100.4%, a little
  more than both, because nothing waits for the next batch.
- **Automatic credit** means that the central bank lends a buyer what it is short of, backed by all its bonds, including
  those being bought.
- **NEXUS adds nothing here either.** It proved its batch best at every one of its decisions, so the simple rule is
  already close to the best that can be done at each one. That money matters more than cleverness could have been
  contradicted by this test, and was not.

### Every way of settling

| How trades settle | Average wait per £, no credit | With automatic credit | Settled by the close, no credit | Peak credit |
| --- | --- | --- | --- | --- |
| One by one, as soon as each can | 53.7 minutes | 6.6 | 81.2% | £0.75bn |
| Together, every 2 minutes | 7.1 | 6.8 | 100.0% | £0.31bn |
| Together, every 10 minutes | 8.0 | 7.7 | 100.0% | £0.27bn |
| Together, every 10 minutes, NEXUS | 8.0 | 7.7 | 100.0% | £0.27bn |
| Together, every hour | 13.6 | 13.6 | 100.0% | under £0.01bn |

- **Frequent batches come close to instant settlement without borrowing.** Every 2 minutes without credit, the average pound
  waits half a minute longer than one by one with credit.
- **Settling together still saves credit.** It needs less than half as much at the peak, for almost the same delay.

### What safety costs

Letting bonds and money move apart, each as soon as it can, brings the average wait to 6.9 minutes. That is no better than
settling them jointly with credit, and it leaves one side exposed for 6.5 minutes on the average pound. **So moving both
together costs almost nothing in delay, if there is offsetting or credit.** What the exposure could lose is not measured.

### Loans and sales do not compete for bonds

[Phase 12](#does-it-matter-how-fast-collateral-can-move) left open whether a bond backing a loan could be stuck when its owner
wants to sell it. It cannot be here: the buyer pays more than was lent against the bond, so the sale repays the loan. In
hundreds of random cases every such sale settled. No clever allocation is needed, as long as there is one haircut and both sides
move together.

### Other settings

The same three comparisons on 100 of the days, described and not tested, with 95% intervals:

| Setting | 1. Together, no credit | 2. Together, with credit | 3. NEXUS |
| --- | --- | --- | --- |
| A third of the dealers' own money and bonds | 95.0% (94.9 to 95.1) | −0.3% (−0.8 to 0.4) | 0.4% (0.4 to 0.5) |
| Three times as much | 45.9% (37.7 to 52.9) | −6.5% (−7.0 to −5.7) | 0.0% (0.0 to 0.1) |
| Dealers cover their positions every 2 hours, not every hour | 73.3% (71.9 to 74.6) | −0.7% (−1.1 to −0.2) | 0.2% (0.1 to 0.2) |
| Dealers never cover | 1.4% (1.3 to 1.5) | 0.0% (−0.1 to 0.0) | 2.1% (1.9 to 2.2) |
| Some clients deliver late | 80.1% (78.9 to 81.1) | −0.4% (−1.0 to 0.2) | 3.3% (2.6 to 4.1) |
| Trades of up to £5bn, not £1bn | 87.0% (86.1 to 87.7) | −2.5% (−3.1 to −1.8) | 0.1% (0.1 to 0.1) |

- **Covering matters most, and it is my assumption.** Dealers borrow or lend bonds each hour to cover what they have
  bought or sold. If they never do, no method settles more than 58% of value, and offsetting is worth almost
  nothing. The first finding depends on this.
- **With plenty of money and bonds, batches are slightly worse** than settling one by one with credit, because trades wait
  for the next batch.
- **NEXUS's best case is 3.3%,** when some clients deliver late. That is still below the 5% bar.
- **If every trade is known from the opening,** as when trades are agreed the day before, a batch settles everything at
  once with no credit. One by one, 34% of value stays unsettled without credit, and removing that takes £10.3bn of it at the
  peak. This follows from how the days are built, because every position is covered.

### Limits of this test

- **The size of these effects is less reliable than their direction.** Dealers' own money and bonds, when trades happen
  and how positions are covered are assumptions.
- **The planning trial suggested that offsetting was still worth 6% with credit.** Some clients in it could not always pay
  or deliver, which was a mistake. The study removes that (D-75), and the 6% goes with it.
- **Nobody defaults and prices do not move.** So the value of safety is not measured in pounds. The [next
  test](#when-something-breaks-does-fast-settlement-contain-it) adds failures and lost credit.
- **Automatic credit is free and has no limit but the bonds behind it.** Real systems set limits and may charge.
- **Only one kind of security,** and everyone holds money directly at the central bank.
- **This says nothing about tokenized systems as such.** It measures speed, joint delivery and offsetting, whatever
  provides them. Existing systems, such as Europe's, already optimize batches and offer automatic credit.

Tables: [test](../results/securities/summary.md), [development](../results/securities-development/summary.md).

## When something breaks, does fast settlement contain it?

The test above covers days when nothing goes wrong. This one runs the same kind of day, stops the credit, fails the largest
dealer, or both, at a random time between one and eight hours after the opening. It followed [a plan](PLAN_CONTAGION.md)
approved beforehand, on 400 new days with three tests fixed in advance. **Knock-on damage** is the extra share of value that
goes unsettled between the others, against the same day with nothing wrong. The failed dealer's own trades do not count.

**The answers**

| Test | Result (98.3% interval) | Finding |
| --- | --- | --- |
| 1. Credit stops: cut in delay after it, together every 2 minutes against one by one | 79.4% (78.0 to 80.5) | Settling one by one is fragile |
| 2. The largest dealer fails: knock-on damage, together every 2 minutes with credit | 0.10% of value (0.08 to 0.12) | The failure is contained |
| 3. Both at once: knock-on damage, one by one less once at the end of the day | 5.86 points more (4.76 to 6.90) | The fastest way is the more dangerous |

- **"Either offsetting or credit is enough" holds only while the credit lasts.** That was the finding of the
  [test above](#what-does-settling-bond-trades-one-by-one-cost). If credit stops for the rest of the day, 8.2% of value goes
  unsettled one by one, and none in batches. The average pound waits 36 minutes after the shock, against 7.
- **Settling through the day contains a dealer's failure.** Trades worth £0.2bn are open with the failed dealer when it
  goes, against £6.7bn if everything settles at the end of the day.
- **One by one was worse than the end of the day on 311 of the 400 days** when both happened. The third finding depends on
  the setting, though, and [can reverse](#the-third-finding-depends-on-the-setting).
- **Batches every 2 minutes did well in every case tried.** Knock-on damage stayed below 1% of value on average, even
  with both shocks at once.

### Every way of settling, when things go wrong

| How trades settle | Unsettled if credit stops | Knock-on damage, largest dealer fails | Both at once | Open with the failed dealer |
| --- | --- | --- | --- | --- |
| One by one, with credit | 8.22% | 0.10% | 9.07% | £0.21bn |
| Together, every 2 minutes, with credit | 0.00% | 0.10% | 0.18% | £0.22bn |
| Together, every hour, with credit | 0.00% | 0.14% | 0.22% | £0.46bn |
| Together, once at the end of the day, no credit | no credit to lose | 3.20% | 3.20% | £6.65bn |

**A backup removes the damage.** On 100 days, settling one by one and switching to batches when credit stops left nothing
unsettled. The wait after the shock was the same as with batches all day.

### The third finding depends on the setting

On 100 of the days, described and not tested, with 95% intervals. A positive figure means that one by one is worse:

| Setting | Knock-on damage, both shocks: one by one | End of the day | Difference, points |
| --- | --- | --- | --- |
| Base case, all 400 days | 9.07% | 3.20% | 5.9 (5.0 to 6.7) |
| A third of the dealers' own money and bonds | 33.31% | 53.37% | −20.1 (−26.7 to −13.4) |
| Three times as much | 1.08% | 0.78% | 0.3 (−0.1 to 0.7) |
| Lost trades replaced at once | 8.78% | 0.00% | 8.8 (7.6 to 9.9) |
| A middle-sized dealer fails | 8.16% | 0.45% | 7.7 (6.6 to 8.8) |
| The three largest dealers fail | 9.74% | 9.59% | 0.1 (−2.7 to 2.8) |

- **When money and bonds are very short, the end of the day is far worse.** So the result does not show that slow
  settlement is safe.
- **The two fail for different reasons.** One by one suffers mostly from the lost credit. The end of the day suffers from the
  lost trades, and only if nobody replaces them.

### How long credit is gone, and what it costs

| Setting, no dealer failing | Cut from settling together | Unsettled, one by one |
| --- | --- | --- |
| Credit back after half an hour | 1.8% (−0.2 to 4.7) | 0.03% |
| After an hour | 9.2% (6.3 to 12.6) | 0.03% |
| After two hours | 30.1% (25.8 to 34.3) | 0.04% |
| Haircut raised to 20% | −0.6% (−2.6 to 2.4) | 0.03% |
| Haircut raised to 50% | 20.5% (12.9 to 27.5) | 0.58% |
| Haircut raised to 50%, a third of the money and bonds | 71.4% (68.1 to 74.1) | 6.62% |
| Credit gone for the day, a third of the money and bonds | 92.3% (91.8 to 92.8) | 33.14% |
| Credit gone for the day, three times as much | 38.9% (31.0 to 45.5) | 0.92% |

Short outages delay trades but leave almost none unsettled. In the plan's trial a 50% haircut did no harm in the base case. On
these days it did some.

### What the others could lose

If bond prices then fell 10%, the others would lose £10m on average with batches every 2 minutes, and £322m at the end of the
day. The worst days cost £117m and £696m. This is on bonds they had sold to the failed dealer and must now sell for less.

**The central bank lost nothing, but the tests hardly put it at risk.** In the base case the failed dealer never owed it
anything at the moment of failure. In the variations it did on a few days, by up to £229m, and the bonds behind the loan
covered it even with prices down 20%.

### Limits of this test

- **Everyone else carries on as planned.** Real dealers might hold back payments, refuse to trade or call in loans. That
  probably makes the damage too small here.
- **It covers one day.** There are no chains of bankruptcies and no forced sales, so "contained" means within the day's
  settlement and nothing more.
- **It says how bad the shocks are, not how likely.** Losing credit for most of a day is severe, though central banks'
  systems have been down for eight to ten hours.
- **The damage at the end of the day rests on lost trades not being replaced.** If they are, it disappears.
- **The size of these effects is less reliable than their direction,** as in the test above. The amount of money and bonds
  that dealers hold is an assumption, and it changes the third finding.

Tables: [test](../results/shocks/summary.md), [development](../results/shocks-development/summary.md).

## Limits

- **Banks react in two ways only, one at a time.** They can choose their reserves
  ([above](#what-if-banks-choose-their-own-reserves)) or hold payments back
  ([above](#what-if-banks-hold-payments-back)). Doing both together has not been tried, nor has any reaction to
  splitting.
- **Payments are synthetic.** Outside the [CHAPS-like test](#does-it-hold-on-payments-shaped-like-real-ones),
  amounts, shocks and arrival patterns are judgments, not estimates from data. That test shows how much this
  matters: the advantage over the simple rule falls from 16.5% to 0.7%.
- **Reserves are deliberately scarce,** at 4% of daily value, and no bank can borrow during the
  day, except in the [test of credit](#what-does-borrowing-during-the-day-buy). Most value stays unpaid under the simple rules, which leaves unusual room to improve.
- **NEXUS looks at one decision at a time.** It ignores what is still to come, so these figures are
  not the best achievable over a day.
- **The intervals cover day-to-day variation within this model,** not doubt about the model itself.
- **Each variant ran for 100 days,** below the 200 the spec sets for the final run (D-26). The base
  case has the full 200.
- **The thirty pilot days are not part of these figures.** They set the sample size and target delay.

## Reproduce it

All 2,000 scenario-days were run a second time from the saved manifest. Every one of the 10,000 rows
matched exactly, including the fingerprint of each day's journal. Both runs used the same machine,
code and package versions. Other hardware has not been tried.

This repeats the whole run, which takes about four hours on four cores:

```bash
uv run python -m study verify evaluation
```

Add `--every 100` to repeat only one day in every 100, in a few minutes. For the quick tests alone, in about six minutes:

```bash
uv run pytest -m "not gate"
```

The test of the simple rule was also repeated in full, and all 600 rows matched. This takes about 20
minutes:

```bash
uv run python -m study verify challenge
```

Both tests with chosen reserves were repeated in full too. All 8,200 rows of the first matched, and all
51,400 of the second. The first takes about four hours and the second about five:

```bash
uv run python -m study.reaction_study verify
```

```bash
uv run python -m study.reaction_retest verify
```

The test of what limits settlement was repeated in full as well. All 7,660 rows of the first part matched, and all 7,525
of the mixtures and map. They take about two hours and nine. Run one after the other:

```bash
uv run python -m study.limits_study verify-limits
```

```bash
uv run python -m study.limits_study verify-mix
```

The test of credit was repeated in full too. All 8,300 rows matched, with the 450 describing the days. This takes about
an hour:

```bash
uv run python -m study.credit_study verify
```

The test of collateral was repeated in full too. All 12,250 rows matched, with the 450 describing the days. This takes
about 40 minutes:

```bash
uv run python -m study.collateral_study verify
```

The test of bond trades was repeated in full too. All 8,600 rows matched. This takes about 50 minutes:

```bash
uv run python -m study.securities_study verify
```

The test of failures and lost credit was repeated in full too. All 13,200 rows matched. This takes about an hour:

```bash
uv run python -m study.shocks_study verify
```

The test of holding payments back was repeated in full as well, and all 15,400 rows matched. This takes
about five hours:

```bash
uv run python -m study.holding_study verify
```

The CHAPS-like test was repeated in full too, and all 4,260 rows matched, with the 200 rows describing the days.
This takes about 20 minutes:

```bash
uv run python -m study.chaps_study verify
```

The exploratory figures come from three scripts. The first two take a few minutes each. The third is
quick only if the search's saved runs are still in `runs/`, and otherwise takes over an hour:

```bash
uv run python probes/who_waits.py
```

```bash
uv run python probes/largest_first.py
```

```bash
uv run python probes/unsettled.py
```
