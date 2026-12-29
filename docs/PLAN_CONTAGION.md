# Plan: when something breaks, does fast settlement contain it or spread it?

**Approved by the owner on 29 December 2026 as Phase 17, with the recommended choices.** Phases 14 to 16 stay
unplanned. Choices made along the way are D-77 and later in [DECISIONS.md](DECISIONS.md). It builds on [Phase 13](PLAN_SECURITIES.md). **Settling together** means that a group of trades
settles as one batch, so that what a dealer buys can pay for what it sells. **Automatic credit** means that the central
bank lends a buyer what it is short of, backed by its bonds. **Knock-on damage** is value that fails to settle between
the others, over and above the trades of whoever failed.

## Question

Phase 13 found that settling bond trades one by one works as well as settling them together, given automatic credit. That
was on days when nothing went wrong. This phase asks, on the same kind of day:

1. **If the credit stops,** does settling one by one still work?
2. **If the largest dealer fails,** does fast settlement keep the damage with it?
3. **If both happen at once,** is the fastest way of settling safer or more dangerous than the slowest?

**Why this and not the directive's full list.** It names many shocks and channels, among them forced sales, bank runs and
falling currency pegs. Most need balance sheets, prices and behavior that this project does not have and I could not
calibrate. The trial below suggests that within one day the danger is trades that cannot settle, not losses. So the plan
covers failure, a funding freeze, higher haircuts and the losses when prices fall, and leaves out chains of bankruptcies.

## What I found while planning

These are exploratory, from throwaway code outside the ledger, on 12 days that no phase uses. They shaped this plan and
cannot count as results. The shock comes at a random time between one and eight hours after the opening:

| How trades settle | Value unsettled if credit stops | Knock-on damage if the largest dealer fails | If both happen | Trades open with the failed dealer |
| --- | --- | --- | --- | --- |
| One by one, with credit | 7.9% | 0.1% | 8.6% | £0.20bn |
| Together, every 2 minutes, with credit | 0.0% | 0.1% | 0.3% | £0.21bn |
| Together, every hour, with credit | 0.0% | 0.1% | 0.3% | £0.44bn |
| Together, once at the end of the day, no credit | no credit to lose | 4.4% | 4.4% | £7.3bn |

**1. Phase 13's "either is enough" may hold only in calm conditions.** When credit stops for the rest of the day, the average
pound waits 34 minutes one by one, against 7 in batches.

**2. A backup fixes it.** If settlement switches to batches when the credit stops, the damage disappears. An outage of an hour
does little harm either way. Two hours starts to hurt.

**3. Speed does contain a failure.** Settling through the day leaves about 35 times less open with the failed dealer than
settling at the end of it.

**4. Losses are small next to the disruption.** If bond prices moved 10% against them, the others would lose about £12m on average
with batches every 2 minutes, and £356m at the end of the day. The central bank lost nothing in any case tried.

**5. Higher haircuts hardly matter here.** Raising the haircut from 3.5% to 50% at midday changed nothing in the base case,
because dealers hold far more bonds than they borrow against. It did with a third of the money and bonds: 5.5%
unsettled one by one.

**6. The end-of-day damage depends on one assumption.** If others can at once replace the trades they lost, it goes away. The
build would vary this.

**A mistake I caught.** The first version showed about 26% of value unsettled after a failure, whatever the method. That came
from clients who could not deliver after the day was redrawn, not from contagion. It is the same trap as D-75.

## What others have found

| Source | Finding | What it means here |
| --- | --- | --- |
| Capponi and Chang, Federal Reserve Board, 2026 [1] | In theory, faster settlement makes a crisis less likely but more severe once it comes, because it loses offsetting and needs more cash (abstract, pp. 3–4) | The closest work. Test 3 asks whether the second half holds on simulated days, and whether batches escape it |
| European Central Bank, stress test of its payment system, 2017 [2] | Even with collateral values down 70%, 80% to 90% of value would have settled (abstract) | Falling collateral is less dangerous than it sounds, as in point 5 |
| European Central Bank, report on the outage of 27 February 2025 [3] | Payments were down for about 10 hours and securities settlement for about 8. Some participants had trouble supplying collateral | Losing credit or settlement for most of a day does happen |
| Deloitte for the Bank of England, 2015 [4] | The UK's payment system was down for about nine hours on 20 October 2014, while securities went on settling normally | The same in the UK. A freeze lasting the rest of the day is severe but realistic |
| Eisenbach and others, Federal Reserve Bank of New York, revised 2021 [5] | If any of the five most active US banks could not pay, 38% of the network would be affected on average (abstract) | Knock-on damage can be large in payments. Theirs counts banks short of money, not trades unsettled |

**What this could add** is credit, offsetting and speed compared under the same shocks, on the same days. My search was short.
I could not open relevant papers from the International Monetary Fund, the Dutch central bank, the Reserve Bank of
Australia or the Federal Reserve Bank of Kansas City, nor the classic theory by Freixas and Parigi.

## The experiment

### Part A: shocks in the ledger

The bond ledger gains three events, each posted in the journal:

- **A participant fails.** Its unsettled trades are cancelled, it can neither pay nor deliver, and its loan falls due.
- **Credit stops.** No loan may grow, and existing ones run until the close.
- **The haircut changes.** Loans already made stand, but no new one may exceed the new limit.

Without a shock, every day must match Phase 13 exactly.

### Part B: the tests

On 400 new days, each run with and without the shock, with everything before it identical. The ways of settling are one by
one with credit, together every 2 minutes and every hour with and without credit, and together once at the end of the day.

### Part C: variations, described and not tested

- credit that comes back after half an hour, one hour or two hours
- a backup: one by one, switching to batches when credit stops
- haircuts of 20% and 50%
- lost trades replaced at once, or after an hour
- a middle-sized dealer failing, or the three largest at once
- a third and three times the dealers' own money and bonds
- losses if prices then move by 2%, 5% or 10%, for the others and for the central bank.

NEXUS is left out. It made no material difference in Phase 13 and the question here is not about choice.

## How it will be judged

Three tests on new days, with intervals from resampling whole days, widened to 98.3% as before.

| Test | Finding if the interval is | Otherwise |
| --- | --- | --- |
| **1. Credit stops:** delay after the shock, together every 2 minutes against one by one, both with credit until then | Above a 5% cut: settling one by one is fragile. Within ±5%: it is not | Inconclusive |
| **2. The largest dealer fails:** knock-on damage, together every 2 minutes with credit | Below 1% of value: the failure is contained. Above 1%: it spreads | Inconclusive |
| **3. Both at once:** knock-on damage, one by one with credit less once at the end of the day | More than 1 point higher: the fastest way is the more dangerous. More than 1 point lower: it is safer. Within ±1: no material difference | Inconclusive |

**Phase 13's finding that either offsetting or credit is enough can fail here.** It fails under stress if test 1 comes out above
5%.

**What I expect:** test 1 passes easily and test 2 shows containment. Test 3 could go either way. In the trial the difference
was 4.2 points, with an interval from −0.8 to 10.1.

## Changes to the code

- `src/gaia/securities.py` and `src/contract/trades.py`: the three events. This is Phase 13's ledger, so samples of Phase 13 must
  still match exactly.
- `src/study`: two modules, for the shocks and for the study, as before.
- No new dependency.

## Steps and time

| Step | Time, four cores |
| --- | --- |
| 1. Build and test, with faults planted | No long runs |
| 2. Develop on new development days, then freeze settings and commit | Half an hour |
| 3. Run parts B and C | 1 to 2 hours |
| 4. Repeat everything from scratch | 1 to 2 hours |

**About 3 to 4 hours of running.** I ask for a limit of 8, and would stop and ask before passing it.

## Gate 17

| Condition | Evidence required |
| --- | --- |
| The accounts are right | Hand-worked days for each event. On random days with shocks the books balance at every step, no bond is lost, and nothing moves to or from a failed dealer after it fails. Balances rebuild from the journal alone |
| Shocks do only what they say | Before the shock, every day matches the same day without one. Without a shock, days match Phase 13 exactly |
| Settlement is right | A separate, simpler program gives the same trades, balances and loans on random days with shocks |
| Damage is measured right | Knock-on damage, open trades and losses match hand-worked cases and a separate calculation |
| Earlier phases are undisturbed | Samples of each reproduce exactly, and all earlier tests pass |
| The finding is reproducible and reported | The repeat matches in every row. Results are recomputed by separate code, and reported whatever they show |

Faults are planted in copies of the new code, and the tests must catch each one, or the miss is shown to be harmless.

## Choices the owner approved

The owner approved the recommended choice in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| 1. Scope | One day, three questions: credit stops, a dealer fails, or both | Several days with chains of bankruptcies and forced sales, resting on balance sheets I would have to guess |
| 2. How long credit is gone | The rest of the day in the tests, with shorter outages as variations | Two hours in the tests, which is milder |
| 3. Trades lost with the failed dealer | Not replaced that day in the tests, which is the harsher case. Replacement is a variation | Replaced after an hour in the tests |
| 4. NEXUS | Left out | Included, for about a third more running |
| 5. The bar for knock-on damage | 1% of the value of a day's trades. About £0.8bn | Another level that you think fits better |
| 6. Running time | Up to 8 hours | Fewer days, with wider intervals |

## What this cannot show

- **Whether a real failure would spread.** Real dealers would react: hold back payments, refuse to trade or call in loans. Here
  they carry on as planned. That probably understates the damage.
- **How likely any of this is.** The shocks are imposed. The study measures how bad they are, not how often they come.
- **Whether anyone goes bankrupt from it.** Losses are reported in pounds, without a dealer's capital to set them against.
- **Forced sales.** Prices move only as a described variation, and nobody sells because of them.
- **How large the effects are in the real market.** As in Phase 13, dealers' own money and bonds, and how often they cover their
  positions, are my assumptions.

## Sources

Read on 29 December 2026.

1. [Settlement Speed and Financial Stability](https://www.federalreserve.gov/econres/feds/files/2025101r1pap.pdf), Capponi and Chang, Federal Reserve Board, discussion paper 2025-101, revised June 2026
2. [Stress-Testing of liquidity risk in TARGET2](https://www.ecb.europa.eu/pub/pdf/scpops/ecbop183.en.pdf), European Central Bank Occasional Paper 183, 2017
3. [TARGET Services incident of 27 February 2025: post-mortem report](https://www.ecb.europa.eu/press/intro/publications/pdf/ecb.miptopical251107.en.pdf), European Central Bank, 2025
4. [Independent Review of RTGS Outage on 20 October 2014](https://www.bankofengland.co.uk/-/media/boe/files/report/2015/independent-review-of-rtgs-outage-on-20-october-2014.pdf), Deloitte for the Bank of England, 2015
5. [Cyber Risk and the U.S. Financial System: A Pre-Mortem Analysis](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr909.pdf), Eisenbach, Kovner and Lee, Federal Reserve Bank of New York Staff Report 909, revised 2021
