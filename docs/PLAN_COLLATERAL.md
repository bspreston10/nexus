# Plan: does it matter how fast collateral can move?

**Approved by the owner on 28 December 2026 as Phase 12, with the recommended choices.** Choices made along the way
are D-63 and later in [DECISIONS.md](DECISIONS.md). Terms and metrics are defined in [SPEC.md](SPEC.md).
"The simple rule" is the one from Phases 5 and 9 to 11. "Collateral" is what a bank hands over to back a loan. "Pledged"
means handed over, so that it cannot be used elsewhere.

## Question

[Phase 11](RESULTS.md#what-does-borrowing-during-the-day-buy) found that borrowing during the day cuts delay, but it assumed that
every loan was backed. This phase asks what the backing takes:

1. **How much less collateral would banks set aside if they could pledge it only when needed,** and not at the start of the
   day?
2. **How fast must it move?** An hour, ten minutes, or at once?

**Why this and not the directive's full list.** The directive asks about seven kinds of asset, from cash to private credit.
For loans within the day, the Bank of England accepts [only its top grade](https://www.bankofengland.co.uk/markets/eligible-collateral)
of securities, mostly government bonds. With one kind of asset and one place to pledge it, there is nothing for a cleverer
allocation to choose. What is left to vary is when it moves and how fast. That also answers the directive's request to
measure mobility apart from technology: the test varies only the time a transfer takes, whatever system achieves it.

## What I found while planning

These are exploratory, from throwaway code on 30 days that no phase uses. They shaped this plan and cannot count as results.

A bank short of money asks for just enough collateral to cover the loan. It arrives after a fixed time, and then
stays pledged until the close. Borrowing works as in Phase 11, with a limit of 100% of the bank's opening reserves:

| How collateral is pledged | Cut in delay | Pledged, average over the day | Pledged, sum of each bank's peak |
| --- | --- | --- | --- |
| All at the start of the day | 42% (38 to 47) | 7.3% of the day's value | 7.3% |
| When needed, at once | 42% | 1.0% | 1.6% |
| When needed, in 2 minutes | 41% | 1.0% | 1.6% |
| When needed, in 10 minutes | 38% | 1.0% | 1.6% |
| When needed, in 1 hour | 29% (26 to 33) | 1.0% | 1.5% |
| When needed, in 2 hours | 24% | 1.0% | 1.4% |

**1. Pledging when needed saves far more collateral than speed does.** Pledging less at the start of the day also saves
collateral, so the fair comparison is at the same delay. Even with a one-hour wait, banks would set aside about 66% (60 to
71) less at their peaks than if they pledged at the start. With no wait it is about 79%.

**2. Speed still matters for delay.** Against a one-hour transfer, an instant one cut the remaining delay by 18% (16 to 21).
Against ten minutes it cut it by 7% (6 to 8), close to our 5% bar.

**3. Taking collateral back early backfires unless it moves at once.** If banks withdrew it as soon as they repaid, a
one-hour transfer cut delay by 20%, not 29%, because they soon needed it again.

**4. The lender is less protected.** With everything pledged at the start, a bank usually has more pledged than it owes, and the
spare covers a fall in prices. Pledging only what is needed, and taking it back early, removes that cushion. If the bank
worst for the lender failed at the close and prices fell 10%, against a haircut of 3.5%, the loss averaged about £41m, against £5m. If
pledges stayed until the close, it was about the same as pledging everything at the start.

## What others have found

| Source | Finding | What it means here |
| --- | --- | --- |
| Becher and others, 2008 [1] | CHAPS banks typically post collateral at the start of the day. The most they used was about a third of the most they posted (p. 5) | Pledging up front is the right starting point, and the unused part is real |
| The same | Committing collateral for part of a day was probably no cheaper than for all of it (p. 4) | Saving hours may be worth little. I judge by each bank's peak and report the average beside it |
| Bank of England service description, 2018 [2] | Banks can already change what they pledge during the day (p. 29). In 2017 the Bank lent £18.7bn a day on average for CHAPS (p. 11) | Moving it is not new. Speed is the open question. The 100% limit, about £22bn, is close to what was really lent |
| Bank of England workshop, 2018 [3] | Banks said the ability to raise CHAPS money on demand from securities held in CREST, the UK's securities system, could be useful (p. 2) | A real proposal of the kind tested here |
| Bank of England haircuts, June 2026 [4] | Haircuts on UK government bonds with coupons run from 0.5% to 10%, by maturity (p. 1) | Used to measure the lender's risk |
| Pinter and others, 2024 [5] | In autumn 2022 forced sales cut UK government bond prices by about 10%, roughly half of the total fall (abstract) | Falls of 10% and 20% are fair tests of that risk |
| Bank of England Working Paper 286, 2006 [6] | In theory, letting banks use collateral across borders can cut both what they hold and their shortfalls (pp. 4–5) | The idea is old. I claim no novelty for it |
| European Central Bank poster, 2026 [7] | Market data offers no evidence yet that investors pay more for tokenized assets | No reason to assume that tokenized collateral is better |

**What this could add** is a measured value for each step in speed, on days shaped like CHAPS. My search was short and found no
such simulation. I found no published figure for how long a transfer to the Bank takes. Two industry papers on moving
collateral, by DTCC and ISDA, could not be opened, because this environment blocks both sites.

## The experiment

### Part A: collateral in the ledger

Each bank starts with government bonds. Pledging moves some to the central bank, and a loan needs enough pledged, after the
haircut, to back it. The ledger enforces this. Bonds on their way count as set aside but back nothing until they arrive.
With collateral switched off, every earlier day must give exactly the same journal.

### Part B: speed

On 400 new CHAPS-like days, with the simple rule and a limit of 100%:

- everything pledged at the start, at limits of 0, 10%, 25%, 50%, 75% and 100%, for the comparison at equal delay
- pledged when needed, arriving after 0, 2, 10, 30, 60, 120 and 240 minutes.

The three kinds of system in the directive are points on this scale: conventional transfers at an hour or more, one central
manager at about ten minutes, and instant tokenized transfers at zero. **These times are my assumptions.** No source I
could open gives them, so the result is a curve that anyone can read at their own figure.

### Part C: variations

- a limit of 25%
- a quarter pledged at the start and the rest when needed
- pledges taken back as soon as they are not needed
- payments over £100m split
- 50 simple days at the main settings.

### Part D: the lender's risk

For each arrangement, what the lender would lose if the bank worst for it failed at the close and bond prices fell by 5%,
10% or 20%, with haircuts of 3.5% and 8.5%. Loans still unpaid at the close are reported as in Phase 11. This is descriptive:
I found no published basis for a bar.

## How it will be judged

Three tests on new days, with intervals from resampling whole days, widened to 98.3% as in Phases 10 and 11.

| Test | Finding if the interval is | Otherwise |
| --- | --- | --- |
| **1. Pledging when needed,** with a one-hour transfer: the fall in what banks set aside at their peaks, against pledging at the start for the same delay | Above 25%: a material saving. Below 25%: not material | Inconclusive |
| **2. Speed:** an instant transfer against one hour | Above a 5% cut in delay, with the bank-tail guardrail held: speed matters. Within ±5%: it does not | Inconclusive |
| **3. The last step:** an instant transfer against ten minutes | Above a 5% cut, guardrail held: being instant is worth something. Within ±5%: ten minutes is good enough | Inconclusive |

**The idea that instant transfer is what matters can fail here.** It is contradicted if test 3 comes out within ±5%.

**What I expect:** tests 1 and 2 pass. Test 3 is close to its bar and could go either way.

## Changes to the code

- `src/gaia`: bonds, pledges and transfers under way in the ledger and journal, and a pledging step before banks borrow.
  This is the main risk.
- `src/study`: two modules, for collateral and for the study, as in Phase 11.
- NEXUS and the simple rule do not change. No new dependency.

## Steps and time

| Step | Time, four cores |
| --- | --- |
| 1. Build and test, with faults planted | No long runs |
| 2. Develop on new development days, then freeze settings and commit | Half an hour |
| 3. Run parts B to D | 1 hour |
| 4. Repeat everything from scratch | 1 hour |

**About 2 to 3 hours of running.** I ask for a limit of 6, and would stop and ask before passing it.

## Gate 12

| Condition | Evidence required |
| --- | --- |
| The accounts are right | Hand-worked days. On random days every entity balances at every step, no loan is ever made without enough collateral, and no bond is in two places. Balances rebuild from the journal alone |
| Collateral off changes nothing | Samples of every earlier phase reproduce exactly, journals included, and all earlier tests pass |
| Pledging is right | A separate, simpler program gives the same delay, pledges and debts on random days. With no wait, delay matches Phase 11's credit exactly |
| The risk measure is right | Hand-worked cases, and a separate calculation from the journal |
| The finding is reproducible and reported | The repeat matches in every row. Results are recomputed by separate code, and reported whatever they show |

Faults are planted in copies of the new code, and the tests must catch each one, or the miss is shown to be harmless.

## Choices the owner approved

The owner approved the recommended choice in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| 1. Scope | This narrower question | All seven asset classes and ten mechanisms in the directive. Most need data or uses of collateral that the simulation does not have |
| 2. Cleverer allocation | Do not build it. One asset type and one use leave nothing to allocate. Return to it in Phase 13, when securities trades compete for the same bonds | Add a second use now, with invented figures for what it needs |
| 3. Transfer times | An hour, ten minutes and none, as labelled assumptions, with the whole curve reported | Other times that you think fit better |
| 4. Main credit limit | 100% of opening reserves, close to what the Bank lent in 2017 | 25%, Phase 11's modest limit, where the trial's effects were smaller |
| 5. Defaults and margin calls | Measure the lender's possible loss. Leave what follows from a default to Phase 17 | Model price moves and margin calls during the day |
| 6. Running time | Up to 6 hours | Fewer days, with wider intervals |

## What this cannot show

- **What the saved collateral is worth in pounds.** That depends on what else a bank could do with it for part of a day, and
  the best source says perhaps nothing.
- **Whether tokenized systems are fast.** The test values speed. It does not measure any real system.
- **How banks would react.** Easier pledging could change when they pay or how much they hold.
- **Whether a bank that plans ahead needs speed.** One that knew its needs an hour early could do as well with a slow
  transfer as others do with an instant one. So the value of speed here is also a guide to the value of forecasting.
- **Anything certain about real CHAPS.** The days are simulated, from figures of different years.

## Sources

Read on 28 December 2026. Page numbers are those of the PDF file.

1. [Becher, Galbiati and Tudela, 2008](https://www.newyorkfed.org/medialibrary/media/research/epr/08v14n2/0809becher.pdf), Federal Reserve Bank of New York Economic Policy Review
2. [RTGS and CHAPS service description, 2018](https://www.bankofengland.co.uk/-/media/boe/files/payments/rtgs-and-chaps-service-description), Bank of England
3. [Global Liquidity Management Workshop, January 2018](https://www.bankofengland.co.uk/-/media/boe/files/minutes/2018/global-liquidity-management-workshop-29-january-2018.pdf), Bank of England
4. [Summary of haircuts, 18 June 2026](https://www.bankofengland.co.uk/-/media/boe/files/markets/eligible-collateral/summary-tables-of-haircuts-for-bank-lending-operations), Bank of England
5. [Pinter, Siriwardane and Walker, 2024](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2024/fire-sales-of-safe-assets), Bank of England Staff Working Paper 1,089
6. [Bank of England Working Paper 286, 2006](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2006/modelling-the-cross-border-use-of-collateral-in-payment-systems.pdf)
7. [Ghiselli, Mingarelli and Krieghoff, 2026](https://www.ecb.europa.eu/press/conferences/shared/pdf/20261106_money_markets/2026_10_26_MMC_2026_Mingarelli_Tokenised_Finance_MMC26.pdf), European Central Bank
