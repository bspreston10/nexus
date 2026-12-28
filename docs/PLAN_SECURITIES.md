# Plan: what does settling bond trades at once cost, and what makes up for it?

**Approved by the owner on 28 December 2026 as Phase 13, with the recommended choices.** Choices made along the way
are D-69 and later in [DECISIONS.md](DECISIONS.md). Metrics are defined in [SPEC.md](SPEC.md). Three terms
matter here. **Delivery versus payment** means that bonds and money change hands together or not at all. **Settling
together** means that a group of trades is settled as one batch, so that what a bank buys can pay for what it sells.
**Automatic credit** means that the central bank lends a buyer the money at once, backed by the very bonds being bought.

## Question

Instant settlement of each trade is often presented as the goal. It gives up the offsetting that batches allow. This
phase asks, for UK government bonds traded and settled on the same day:

1. **How much does settling trades one by one slow things down,** compared with settling them together?
2. **Does automatic credit make up for it?**
3. **Is there anything left for a cleverer choice of trades,** which is where NEXUS would come in?

**Why this and not the directive's full list.** It asks to separate speed, joint delivery, offsetting, optimization,
tokenization and ledger technology. The first four can be switched on and off here. The last two matter in this
simulation only through the first four, so they get no switch of their own. Adaptive timing would need a gain from
timing that the trial below did not show.

## What I found while planning

These are exploratory, from throwaway code outside the ledger, on 12 days that no phase uses. They shaped this plan and
cannot count as results. Nineteen dealers trade with clients and with one another, and each hour borrow or lend bonds to
cover what they have bought or sold. Their own money is 10% of a day's trading, and their bonds 20%. Delay runs from the
moment a trade is agreed:

| How trades settle | Delay D, no credit | Delay D, automatic credit | Value settled by the close, no credit |
| --- | --- | --- | --- |
| One by one, as soon as each can | 0.181 | 0.022 | 80% |
| Together, every 2 minutes | 0.023 | 0.021 | 100% |
| Together, every 10 minutes | 0.025 | 0.024 | 100% |
| Together, every hour | 0.043 | not run | 100% |

**1. Offsetting and credit do much the same job.** Either one alone removes about 88% of the delay of settling one by one.
Adding the second removes little more: 6% of what is left (2 to 10) for settling together, once there is credit.

**2. NEXUS adds nothing again:** a cut of 0.1% (0.0 to 0.2) against a simple rule that also settles trades together. Its best
case was 1.7%, with dealers that never cover their positions.

**3. Safety is dear only when both are missing.** Letting bonds and money move separately would cut delay as much as
settling together does, but one side would be exposed for about 7 minutes on the average pound. With settling together or
with automatic credit, delivery versus payment costs almost nothing in delay.

**4. Using the same bonds for trades and loans is not a problem to optimize.** [Phase 12](PLAN_COLLATERAL.md) left this open. A
bond that backs a loan can always be sold, because its buyer pays more than was lent against it. So the loan can be
repaid from the sale, and no clever allocation is needed. This holds with one haircut and delivery versus payment. The
build would test it.

**5. Scarcity decides the size of all this.** With three times the money and two and a half times the bonds, settling one by one
took twice as long as settling together every 2 minutes, not eight times. If dealers never cover their positions, more
than a third of the value fails to settle, with the simple rule or NEXUS.

## What others have found

| Source | Finding | What it means here |
| --- | --- | --- |
| UK Debt Management Office, to 25 September 2026 [1] | £51bn a day over 52 weeks: £21.3bn with customers and £29.7bn with other dealers and professionals. The data add up every dealer's reports, so a trade between two dealers probably counts twice | Sets the size of the market, and the split by maturity |
| The same | Concentration index of 739 over those weeks | As if about 14 equal dealers traded. Sets how trading is spread |
| Bank of England Working Paper 1,019 [2] | Average trade by kind of client before the 2022 crisis: £2.5m to £16.5m (p. 67) | Sets trade sizes |
| Bank of England Working Paper 991 [3] | On average 19 dealers and 168 clients active a day in 2016 (p. 13) | Sets the number of participants |
| Bank of England Working Paper 1,026 [4] | Clearing trades through one central party would have cut some dealers' unsettled exposures by up to 80% (abstract). A US study it cites found 60% fewer settlement obligations (p. 6) | Offsetting is large in practice. In my trial it is 44% for dealers, so I may understate it |
| European Central Bank, 2025 report [5] | In Europe's shared system 98.0% of value settled on the day due. Automatic credit averaged €141bn a day, 82% of it backed by the bonds being bought (pp. 30, 32) | Automatic credit is real and heavily used |
| European Central Bank, settlement algorithms [6] | The system already looks for the best set of trades to settle together, within the money and securities available (pp. 4–6) | Optimizing batches is current practice. I claim no novelty for it |
| Bank of England service description, 2018 [7] | CREST, the UK system, created £29.7bn a day of such credit in 2017 (p. 11) | The UK has it too |

**What this could add** is offsetting, credit, joint delivery and choice measured on the same days, one at a time. My search was
short. I could not open several relevant pages, including two on instant settlement from the Bank for International
Settlements and the Federal Reserve Bank of New York.

## The experiment

### Part A: trades in a ledger

A separate double-entry ledger for bonds and money, by participant and by bond. It accepts a batch only if every trade in it
delivers against payment, and nobody ends short of money or of any bond. Automatic credit is a loan backed by the
borrower's bonds, less a 3.5% haircut. The payment ledger of earlier phases is not touched.

### Part B: the main comparison

On 400 new days: one by one, and together every 2 minutes, each with and without automatic credit, under the simple rule.

### Part C: choice

NEXUS, extended to money and bonds at once, against the simple rule, together every 10 minutes, with and without credit.
Every choice it calls best carries the solver's proof.

### Part D: variations, described and not tested

- together every 10 and 60 minutes
- all trades known at the start, as when they are agreed the day before
- bonds and money moving separately, with the value left exposed and for how long
- three times and a third of the dealers' own money and bonds
- dealers that cover their positions every two hours, or not at all
- clients that deliver late, for 2% of value, about the share that fails in Europe.

## How it will be judged

Three tests on new days, with intervals from resampling whole days, widened to 98.3% as before. Dealers' delay takes the
place of the bank-tail guardrail: a finding of "matters" also needs delay at the worst-served tenth of dealers to rise by no
more than 2 points.

| Test | Finding if the interval is | Otherwise |
| --- | --- | --- |
| **1. Offsetting without credit:** together every 2 minutes against one by one | Above a 5% cut in delay: offsetting matters. Within ±5%: it does not | Inconclusive |
| **2. Offsetting with credit:** the same, with automatic credit | Within ±5%: credit makes up for losing the offsetting. Above 5%: it does not fully | Inconclusive |
| **3. NEXUS** against the simple rule, together every 10 minutes, no credit | Within ±5%: no material gain. Above 5%: choosing trades well is worth it | Inconclusive |

**The idea that money matters more than cleverness can fail here.** It is contradicted if test 3 comes out above 5%.

**What I expect:** test 1 passes easily. Test 2 is close to its bar and could go either way. Test 3 shows no gain.

## Changes to the code

- `src/gaia`: a new module for the securities ledger and its days. It reuses the journal.
- `src/nexus`: the simple rule and NEXUS for trades, as new policies. The existing ones do not change.
- `src/study`: two modules, for the days and for the study, as before.
- No new dependency.

## Steps and time

| Step | Time, four cores |
| --- | --- |
| 1. Build and test, with faults planted | No long runs |
| 2. Develop on new development days, then freeze settings and commit | Half an hour |
| 3. Run parts B to D | 1 to 2 hours |
| 4. Repeat everything from scratch | 1 to 2 hours |

**About 3 to 4 hours of running.** I ask for a limit of 8, and would stop and ask before passing it.

## Gate 13

| Condition | Evidence required |
| --- | --- |
| The accounts are right | Hand-worked days. On random days every participant's books balance at every step, each bond's total never changes, nobody is short of a bond, and every loan is backed. Balances rebuild from the journal alone |
| Delivery versus payment holds | Bonds and money move in the same record or not at all. Random hostile requests are checked against a separate model |
| Settlement is right | A separate, simpler program gives the same trades, balances and loans on random days |
| NEXUS is right | On 1,000 small random queues it matches the best batch found by trying them all, with and without credit |
| Earlier phases are undisturbed | Samples of each reproduce exactly, and all earlier tests pass |
| The finding is reproducible and reported | The repeat matches in every row. Results are recomputed by separate code, and reported whatever they show |

Faults are planted in copies of the new code, and the tests must catch each one, or the miss is shown to be harmless.

## Choices the owner approved

The owner approved the recommended choice in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| 1. Scope | This narrower question, with one kind of security | Everything in the directive's list, much of which needs data I could not find |
| 2. Tokenization and ledger technology | No separate switch. Report what speed, joint delivery and offsetting are worth, whatever provides them | Model a technology's own costs, which would be guesses |
| 3. A cleverer allocation of bonds between trades and loans | Do not build it. Test the argument that a sale always repays the loan | Build it now |
| 4. Dealers' own money and bonds | 10% and 20% of a day's trading, as labelled assumptions, varied threefold | Other levels that you think fit better |
| 5. Defaults and price moves | Report what is left exposed and for how long. Leave losses to Phase 17 | Model a dealer's failure now |
| 6. Running time | Up to 8 hours | Fewer days, with wider intervals |

## What this cannot show

- **How large these effects are in the real market.** Dealers' own money and bonds, when trades happen, how often dealers cover
  positions and which bonds trade most within a maturity band are all my assumptions. The directions are more
  reliable than the sizes.
- **What next-day settlement is worth.** With all trades known ahead and every position covered, dealers need almost nothing by
  construction. The simulation can show that, but not test it.
- **Whether dealers would behave the same.** Instant settlement could change when they trade and what they hold.
- **What it costs in pounds.** The cost of delay is not public.

## Sources

Read on 28 December 2026. Page numbers are those of the PDF file.

1. [Gilt turnover data](https://www.dmo.gov.uk/data/gilt-market/turnover-data), UK Debt Management Office: weekly turnover, turnover by maturity band, and the concentration (Herfindahl) index
2. [An anatomy of the 2022 gilt market crisis, 2023](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2023/an-anatomy-of-the-2022-gilt-market-crisis.pdf), Bank of England Staff Working Paper 1,019
3. [Di Gangi and others, 2022](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2022/links-between-government-bond-and-futures-markets.pdf), Bank of England Staff Working Paper 991
4. [Baranova and others, 2023](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2023/the-potential-impact-of-broader-central-clearing-on-dealer-balance-sheet-capacity.pdf), Bank of England Staff Working Paper 1,026
5. [TARGET Services Annual Report 2025](https://www.ecb.europa.eu/press/targetservar/pdf/ecb.targetservar2025.en.pdf), European Central Bank
6. [T2S night-time settlement algorithms: objectives](https://www.ecb.europa.eu/paym/target/t2s/profuse/shared/pdf/T2S_NTS_algorithms_objectives_V1.1.pdf), European Central Bank
7. [RTGS and CHAPS service description, 2018](https://www.bankofengland.co.uk/-/media/boe/files/payments/rtgs-and-chaps-service-description), Bank of England
