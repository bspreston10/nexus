# Plan: what does intraday credit buy, and what does it cost?

**Approved by the owner on 28 December 2026 as Phase 11, with the recommended choices.** Choices made along the way
are D-58 and later in [DECISIONS.md](DECISIONS.md). Terms and metrics are defined
in [SPEC.md](SPEC.md). "The simple rule" is the one from Phases 5, 9 and 10. "Credit" here means money borrowed and meant
to be repaid within the same day.

## Question

Phase 10 found that on CHAPS-like days NEXUS adds nothing, splitting large payments cuts delay by 14%, and the same money
placed ideally would cut it by 85%. That last figure needs perfect foresight. This phase asks what borrowing, which
needs none, can achieve:

1. **How much delay does each pound borrowed remove,** and how much is left unpaid at the close?
2. **Once banks can borrow, is there anything left for cleverer methods to win,** either in choosing payments (NEXUS) or
   in choosing when to borrow?

**Why the question is about cost.** Without limits, borrowing removes nearly all delay whatever else is done: any payment
can go at once, and a debt takes its place. "Does credit help?" is therefore not worth testing alone.

## What I found while planning

These are exploratory, from throwaway code outside the ledger, on 58 days that no phase uses. They shaped this plan
and cannot count as results.

A bank borrows only when a queued payment is short of money, repays as soon as its queue allows, and takes no new
loan in the last hour. The limit is a share of its opening reserves. On 40 CHAPS-like days, with the simple rule:

| Borrowing limit | Cut in delay | On loan, average over the day | On loan, peak | Unpaid at the close |
| --- | --- | --- | --- | --- |
| 10% of a bank's reserves | 6% | 0.06% of the day's value | 0.19% | 0.01% |
| 25% | 16% (14 to 18) | 0.15% | 0.43% | 0.05% |
| 100% | 47% (43 to 51) | 0.43% | 1.07% | 0.31% |
| 200% | 63% | 0.58% | 1.33% | 0.55% |
| None, on 12 other days | 82% | 0.69% | 1.53% | 0.79% |

**1. Borrowing works like extra reserves, but uses far less money.** Doubling every bank's reserves cuts delay by 49%, and
means holding another 6.9% of the day's value all day. Borrowing up to the same amount cuts it by 47%, with 0.43% on
loan on average.

**2. Who lends hardly matters for delay.** Loans from banks with idle money and loans from the central bank gave the same
cuts, to within 0.1 points. Some bank nearly always had enough to lend.

**3. NEXUS still adds nothing on these days:** 0.1 points or less at limits of 25% and 100%. On six simple days it still cut
delay by about 17% at the 100% limit. The gain disappeared only with unlimited credit.

**4. There is little room for cleverer borrowing at the larger limit.** I computed the least credit that could give the
same delay, with perfect foresight and free splitting, on eight days. At the 100% limit it was 0.35% of value on
average, against 0.43% actually used. With payments split at £100m it was 0.43% against 0.45%. At the 25% limit there is
more room, 0.02% against 0.15%, but splitting alone can win much of that.

**5. The unsolved problem is repayment.** At the 100% limit some loans were unpaid at the close on 39 of 40 days. Stopping
new loans two hours before the close instead of one cut the unpaid amount to about a third, on 12 days, and the
cut in delay fell only from 45% to 41%.

## What others have found

| Source | Finding | What it means here |
| --- | --- | --- |
| Jurgilas and Žikeš, 2012 [1] | "There is no explicit private intraday money market" (p. 6). The hourly rate implied by overnight loans was 0.1 basis points before the 2007 crisis and 1.56 during it (p. 9). A basis point is a hundredth of a per cent. The Bank of England's own intraday credit is interest-free, against collateral (p. 7) | Lending between UK banks would be a new market, not a description of CHAPS. The rates give a range of prices |
| Ball and others, 2011 [2] | UK intraday credit is free but needs eligible collateral. The US charges for unsecured credit (p. 7). A bank short of cash at the end of the day may be unable to repay (p. 21) | Central bank credit is the realistic case, and unpaid loans are a known worry |
| Bank of England, 2021 [3] | CHAPS settlement banks must be able to obtain intraday liquidity on demand (p. 13) | Borrowing when short, not on a schedule, is the natural baseline |
| Beyeler and others, 2006 (in [RESEARCH.md](RESEARCH.md)) | A small flow through a lending market relieves much of the queue | Finding 1 is probably an old result on new data. I claim no novelty for it |

**What this could add** is a measured limit on cleverer borrowing, and choosing, splitting and credit compared on the same
days. My search was short. I could not open the Bank of Canada's paper on delay and intraday liquidity, or the
Federal Reserve's guide to its credit policy, because this environment blocks both sites.

**One caution about our own days.** The 6% of value that CHAPS-like banks hold is a published figure for all the intraday
liquidity they used, and some of that was probably central bank credit already. Credit here means credit on top of
that.

## The experiment

### Part A: credit in the ledger

Loans become entries in the double-entry ledger, for central bank credit and for loans between banks. The ledger, not
the policy, enforces the limit, and rejects any loan that breaks it. With credit switched off, every earlier day must
give exactly the same journal. Unpaid loans stay on the books at the close as debts.

### Part B: what credit buys

On 200 new CHAPS-like days, with limits of 0, 10%, 25%, 50%, 100% and 200% of a bank's reserves:

- the simple rule with central bank credit, at every limit
- the same with loans between banks, at 25% and 100%
- NEXUS, and payments split at £100m, at 0, 25% and 100%.

A shorter run on 50 simple days uses limits of 0, 25% and 100% with the simple rule and NEXUS.

### Part C: how much room is left

For each CHAPS-like day at the 100% limit, with and without splitting, the least average credit that gives the same delay,
from a linear program with a proof checked by separate code, as in Phase 10. No forecast or joint optimization of
payments and loans can do better, so this tests them all without building any.

### Part D: repayment

New loans stop 0, 1, 2 or 3 hours before the close, at limits of 25% and 100%. This gives the trade-off between delay and
unpaid loans. It is descriptive.

### What it costs

Nobody knows what an hour's delay costs a bank, so I will not invent a price. I report the **break-even**: how many
pound-hours of delay each pound-hour of credit removes. In the trial it was about 1.3 at the 100% limit, so credit would
pay if an hour's delay costs more than about three-quarters of an hour's borrowing. Beside it goes the daily cost of the
credit at 0.1 and 1.56 basis points an hour. In the trial that was
about £0.14m to £2.2m a day for all banks together. That leaves out the cost of unpaid loans, which is reported separately.

## How it will be judged

Three tests on new days, with intervals from resampling whole days, widened to 98.3% as in Phase 10.

| Test | Finding if the interval is | Otherwise |
| --- | --- | --- |
| **1. A modest limit:** central bank credit at 25%, against none, simple rule | Above a 5% cut, with the bank-tail guardrail held: a little credit helps materially. Within ±5%: it does not | Inconclusive |
| **2. NEXUS with that credit,** against the simple rule with the same credit | Within ±5%: still no material gain. Above 5%, guardrail held: credit makes choosing worth it | Inconclusive |
| **3. Room for cleverer borrowing:** the share of credit in use that was avoidable, at the 100% limit without splitting | Below 25%: forecasting and joint optimization are not worth building. Above 25%: they deserve a phase | Inconclusive |

**The hypothesis that money matters more than method can fail here.** It is contradicted if NEXUS cuts delay by more, with
credit at 25%, than that credit itself does.

**What I expect:** test 1 passes, test 2 shows no gain, and test 3 comes out below 25%, though 18% on eight days leaves that
one open.

## Changes to the code

- `src/gaia`: loans, repayments and limits in the ledger and journal, and a borrowing step after each decision. This is the
  first change to the ledger since V1, and the main risk.
- `src/study`: two modules, for credit and for the study, as in Phase 10.
- NEXUS and the simple rule do not change. No new dependency.

## Steps and time

| Step | Time, four cores |
| --- | --- |
| 1. Build and test, with faults planted | No long runs |
| 2. Develop on new development days, then freeze settings and commit | 1 hour |
| 3. Run parts B to D | 2 to 3 hours |
| 4. Repeat everything from scratch | 2 to 3 hours |

**About 5 to 7 hours of running.** Phase 10 took about twice its estimate, so I ask for a limit of 12, and would stop and ask
before passing it.

## Gate 11

| Condition | Evidence required |
| --- | --- |
| The accounts are right | Hand-worked days. On random days every entity balances at every step, no limit is ever broken, and total reserves change only by central bank credit. Balances rebuild from the journal alone |
| Credit off changes nothing | Samples of every earlier phase reproduce exactly, journals included, and all earlier tests pass |
| Borrowing is right | A separate, simpler program gives the same delay and debts on random days |
| The limit on cleverer borrowing is right | Hand-worked cases, a second solver, and a proof for each day checked by separate code |
| The finding is reproducible and reported | The repeat matches in every row. Results are recomputed by separate code, and reported whatever they show |

Faults are planted in copies of the new code, and the tests must catch each one.

## Choices the owner approved

The owner approved the recommended choice in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| 1. Scope | This narrower question | All eight mechanisms and five borrowing methods in the directive. Emergency lending is a higher limit under another name. Scheduled lending needs forecasts, which Part C tests at their best |
| 2. Forecasting and joint optimization | Build neither unless test 3 finds room | Build both now |
| 3. Loans between banks | Keep them as a comparison, described as a market that does not exist in the UK | Leave them out, saving some ledger work |
| 4. Collateral | Report how much credit needs backing, and leave types of collateral to Phase 12 | Add government securities to the balance sheets now |
| 5. Unpaid loans | Measure them. Leave what follows from a default to Phase 17 | Model losses now, which needs assumptions we cannot support |
| 6. Running time | Up to 12 hours | Leave out simple days, saving perhaps an hour |

## What this cannot show

- **How banks would react.** Free credit could change when they send payments or how much they hold.
- **What credit is worth in pounds.** That needs the cost of delay, which is not public.
- **What happens after a default.** Unpaid loans are counted, not followed into the next day.
- **Anything certain about real CHAPS.** The days are simulated, from figures of different years.

## Sources

Read on 28 December 2026. Page numbers are those of the PDF file.

1. [Jurgilas and Žikeš, 2012](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2012/implicit-intraday-interest-rate-in-the-uk-unsecured-overnight-money-market.pdf), Bank of England Working Paper 447
2. [Ball, Denbee, Manning and Wetherilt, 2011](https://www.bankofengland.co.uk/-/media/boe/files/financial-stability-paper/2011/intraday-liquidity-risk-and-regulation), Bank of England Financial Stability Paper 11
3. [Bank of England Settlement Accounts, 2021](https://www.bankofengland.co.uk/-/media/boe/files/payments/boesettlementaccounts), section 5
