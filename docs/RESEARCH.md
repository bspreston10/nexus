# Research notes

Choosing the best set of queued payments under fixed liquidity is a known problem, so V1 is not new
in kind. Its contribution would be a controlled breakdown of where any gain comes from, and who
waits longer for it.

Sources were read on 23 December 2026.

| Source | Finding used here |
| --- | --- |
| [CHAPS LSM guide, 2021](https://www.bankofengland.co.uk/-/media/boe/files/payments/liquidity-saving-mechanism-user-guide.pdf), pp. 5–6, 15 | Matched payments settle gross and simultaneously, legally distinct from netting. Unfunded payments are dropped from the bottom of a sorted list. Early submission is a key benefit. A better algorithm was already planned |
| [Bank of England, 2014](https://www.bankofengland.co.uk/-/media/boe/files/quarterly-bulletin/2014/how-has-the-liquidity-saving-mechanism-reduced-banks-intraday-liquidity-costs-in-chaps.pdf) | Intraday liquidity averaged about £21.2bn before the LSM and £16.9bn after, on about £280bn of daily payments: roughly 7.6% and 6.0% |
| [Galbiati and Soramäki, 2010](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/liquidity-saving-mechanisms-and-bank-behaviour.pdf), pp. 6, 9 | Selecting the largest payable set is computationally hard. With a strict payment order an exact method exists, credited to Bech and Soramäki |
| [McMahon et al., 2023](https://arxiv.org/abs/2209.15392) | Reordering batches of 70 payments saved an average of C$240m in daily liquidity on Canadian data, against original order |
| [Garratt et al., BIS, 2025](https://www.bis.org/publications/working-paper-1318-auction-based-liquidity-saving-mechanisms) | Many LSMs use fast heuristics that are generally suboptimal. The paper replaces them with auctions |

Read on 27 December 2026, for [Phase 10](PLAN_WHAT_LIMITS.md):

| Source | Finding used here |
| --- | --- |
| [Denbee and Norman, 2010](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/the-impact-of-payment-splitting-on-liquidity-requirements-in-rtgs.pdf), pp. 15–16, 21, 30 | Shares of value in large CHAPS payments, and what net payers owe, on four days in 2008–09. Splitting shortens queues without offsetting. Whether it helps with offsetting "would need to be demonstrated" |
| [Beyeler and others, 2006](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr259.pdf), p. 13 | When money is short, a small flow through a lending market relieves much of the queue |
| [Owen and Prieur, 2017](https://arxiv.org/abs/1610.02080), section 3 | Shapley values divide a total among inputs, sharing joint effects equally |

Read on 28 December 2026, for [Phase 11](PLAN_CREDIT.md). Page numbers are those of the PDF file:

| Source | Finding used here |
| --- | --- |
| [Jurgilas and Žikeš, 2012](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2012/implicit-intraday-interest-rate-in-the-uk-unsecured-overnight-money-market.pdf), pp. 6–7, 9 | The UK has no explicit private market for loans within the day. Overnight loans implied 0.1 basis points an hour before the 2007 crisis and 1.56 during it. The Bank of England's intraday credit is free, against collateral |
| [Ball and others, 2011](https://www.bankofengland.co.uk/-/media/boe/files/financial-stability-paper/2011/intraday-liquidity-risk-and-regulation), pp. 7, 21 | UK intraday credit needs eligible collateral. A bank short of cash late in the day may be unable to repay |
| [Bank of England Settlement Accounts, 2021](https://www.bankofengland.co.uk/-/media/boe/files/payments/boesettlementaccounts), p. 13 | CHAPS settlement banks must be able to obtain intraday liquidity on demand |

Also read on 28 December 2026, for [Phase 12](PLAN_COLLATERAL.md), whose list of sources has the full details:

| Source | Finding used here |
| --- | --- |
| [Becher and others, 2008](https://www.newyorkfed.org/medialibrary/media/research/epr/08v14n2/0809becher.pdf), pp. 4–5 | CHAPS banks typically posted collateral at the start of the day, and used about a third of it at most. Posting for part of a day was probably no cheaper |
| [Bank of England service description, 2018](https://www.bankofengland.co.uk/-/media/boe/files/payments/rtgs-and-chaps-service-description), pp. 11, 29 | Banks can change what they pledge during the day. In 2017 the Bank lent £18.7bn a day on average for CHAPS |
| [Bank of England workshop, 2018](https://www.bankofengland.co.uk/-/media/boe/files/minutes/2018/global-liquidity-management-workshop-29-january-2018.pdf), p. 2 | Banks thought it could be useful to raise CHAPS money on demand from securities held elsewhere |
| [Bank of England haircuts, 2026](https://www.bankofengland.co.uk/-/media/boe/files/markets/eligible-collateral/summary-tables-of-haircuts-for-bank-lending-operations) and [eligible collateral](https://www.bankofengland.co.uk/markets/eligible-collateral) | 3.5% for UK government bonds of 5 to 10 years with coupons. Only the top grade of securities backs loans within the day |
| [Pinter and others, 2024](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2024/fire-sales-of-safe-assets), abstract | Forced sales cut UK government bond prices by about 10% in autumn 2022, roughly half of the total fall |

Also read on 28 December 2026, for [Phase 13](PLAN_SECURITIES.md), whose list of sources has the full details:

| Source | Finding used here |
| --- | --- |
| [UK Debt Management Office](https://www.dmo.gov.uk/data/gilt-market/turnover-data), to 25 September 2026 | £51bn a day over 52 weeks, with a concentration index of 739 |
| [Bank of England Working Paper 1,019](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2023/an-anatomy-of-the-2022-gilt-market-crisis.pdf), p. 67 | Average trades of £2.5m to £16.5m, by kind of client |
| [Working Paper 991](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2022/links-between-government-bond-and-futures-markets.pdf), p. 13 | 19 dealers and 168 clients active on an average day in 2016 |
| [Working Paper 1,026](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2023/the-potential-impact-of-broader-central-clearing-on-dealer-balance-sheet-capacity.pdf), abstract and p. 6 | Clearing through one central party would have cut some dealers' unsettled exposures by up to 80% |
| [European Central Bank, 2025 report](https://www.ecb.europa.eu/press/targetservar/pdf/ecb.targetservar2025.en.pdf), pp. 30, 32 | 98.0% of value settled on the day due. Automatic credit averaged €141bn a day |
| [European Central Bank, settlement algorithms](https://www.ecb.europa.eu/paym/target/t2s/profuse/shared/pdf/T2S_NTS_algorithms_objectives_V1.1.pdf), pp. 4–6 | Europe's system already looks for the best set of trades to settle together |
| [Bank of England service description, 2018](https://www.bankofengland.co.uk/-/media/boe/files/payments/rtgs-and-chaps-service-description), p. 11 | The UK's system created £29.7bn a day of automatic credit in 2017 |

Relevant pages from the Bank for International Settlements and the Federal Reserve Bank of New York could not be opened.

Read on 29 December 2026, for [Phase 17](PLAN_CONTAGION.md):

| Source | Finding used here |
| --- | --- |
| [Capponi and Chang, 2026](https://www.federalreserve.gov/econres/feds/files/2025101r1pap.pdf), abstract and pp. 3–4 | In theory, faster settlement makes a crisis less likely but more severe, because it loses offsetting and needs more cash |
| [European Central Bank Occasional Paper 183, 2017](https://www.ecb.europa.eu/pub/pdf/scpops/ecbop183.en.pdf), abstract | Even with collateral values down 70%, 80% to 90% of value would have settled |
| [European Central Bank, 2025](https://www.ecb.europa.eu/press/intro/publications/pdf/ecb.miptopical251107.en.pdf) | On 27 February 2025 payments were down for about 10 hours and securities settlement for about 8 |
| [Deloitte for the Bank of England, 2015](https://www.bankofengland.co.uk/-/media/boe/files/report/2015/independent-review-of-rtgs-outage-on-20-october-2014.pdf) | The UK's payment system was down for about nine hours on 20 October 2014. Securities went on settling |
| [Eisenbach and others, revised 2021](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr909.pdf), abstract | If any of the five most active US banks could not pay, 38% of the network would be affected on average |

The simulation agrees with the second half of Capponi and Chang's theory for trades settled one by one: once credit is lost, the
fastest way does more damage than the slowest, in the base case. Batches every 2 minutes escape it. Theirs is a theory of crises
over time and this is one simulated day, so neither proves the other.

Relevant papers from the International Monetary Fund, the Dutch central bank, the Reserve Bank of Australia and the Federal
Reserve Bank of Kansas City could not be opened, nor the classic theory by Freixas and Parigi.

Bech and Soramäki's own paper could not be opened. Its result is cited through Galbiati and
Soramäki, and proved separately below.

## Why queue order decides the result

**Claim.** If each bank's payments must settle in queue order, LSM finds the largest payable batch.

**Proof.** Take any payable batch that respects queue order. Suppose LSM's first mistake is to drop
one of its payments, sent by bank i. That batch then holds all of i's outgoing payments still in
LSM's set, and no more incoming ones. So i would be short in that batch too, a contradiction. LSM's
result therefore contains every payable batch that respects the order.

Gate 2 checks this by listing every order-respecting batch on 10,000 small random queues.

**When order may be broken.** Bank A holds 10 and owes B 4, 7, 5 and 3, oldest first. FIFO and LSM
settle 4. LSM+ settles 4 and 5. NEXUS settles 7 and 3, and leaves the oldest payment unpaid.

## Limits of V1

- Banks do not react to the policy, so V1 misses the early-submission benefit of a real LSM.
- Settling the most value now can drain a bank that needs those reserves later. NEXUS can therefore
  lose over a whole day even though it wins each decision.
- Payments are synthetic.
