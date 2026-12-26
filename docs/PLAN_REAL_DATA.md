# Plan: does NEXUS still win on payments shaped like real ones?

**Approved by the owner on 26 December 2026, with the recommended choices.** Choices made along the way are
D-44 and later in [DECISIONS.md](DECISIONS.md). "The simple rule" is the one chosen in Phase 5, until step 3
chooses again. Terms and metrics are defined in [SPEC.md](SPEC.md).

## Question

Every result so far uses days whose settings I chose by judgment (D-13). Does NEXUS still beat the simple rule
on days built to match published facts about CHAPS, the UK's system for large payments?

**This would not be a test on real payments.** I found no public record of individual payments from any such
system. It is a test on simulated payments whose main features match published figures.

I chose CHAPS because the Bank of England publishes the most about it, and it already runs an LSM.

## What is published, and how our days compare

| Feature | CHAPS | Our days now |
| --- | --- | --- |
| Mean payment against the median | £1.8m against £4,586 in 2025 [1]: **about 390 times** | 3 times |
| Payments of £1m or less | 94% in 2025 [1] | Not comparable: our amounts have no real scale |
| Value in payments over £1m | 97% in 2021/22 [2] | Not comparable |
| Payments under £10,000 | 56% in 2021/22 [2] | Not comparable |
| Payments a day | 210,482 in 2025 [1] | 2,000 |
| Largest four banks | About 80% of value and of payments, among 14 members, on 17 May 2006 [3] | 58% of value, among 20 |
| Liquidity needed, as a share of value paid | About 6.0% with the LSM and 7.6% before it, 2012–13 [4] | 4% held |
| Value submitted by 08:00, two hours into the day | About 24% with the LSM, 2013–14 [4] | About 20%, spread evenly |
| Time between LSM runs | About 2 minutes [5] | 5 minutes |
| Change in total value from day to day | 13.5% (standard deviation over mean), 253 days of 2025 [6] | 8% |

The first row matters most. **Real payments are far more uneven in size than ours.** A few giant ones carry
most of the value.

The facts come from different years, because no single year has them all. The bank shares are 20 years old, and
CHAPS has more direct members now.

## What a quick trial suggests

I tried this on 40 throwaway days before writing the plan, with rough versions of the settings below:

| Largest payment allowed | Reserves | NEXUS against LSM+ | NEXUS against the simple rule |
| --- | --- | --- | --- |
| £5bn | 6% | 4.9% less delay (3.0 to 7.5) | **1.0% less (0.1 to 2.0)** |
| £5bn | 4% | 15.4% (12.1 to 19.0) | 3.9% (2.5 to 5.5) |
| £1bn | 6% | 4.6% (2.6 to 6.7) | 0.2% (−0.2 to 0.6) |
| £1bn | 4% | 11.2% (8.4 to 13.8) | 0.4% (−0.3 to 1.1) |

**So I expect NEXUS to miss the 5% bar against the simple rule,** after beating it by 16.5% in Phase 5.

A likely reason is that about 30 payments a day are larger than everything their sender holds. In the first
row's setting they are 13% of the value and cause about 60% of the delay under the simple rule. Choosing a
better batch does little for a payment that must wait for money to arrive.

These figures are exploratory. The code was throwaway and untested, and I saw them before writing this plan, so
they cannot count as the result. The test below uses tested code and new days, and is worth running because
"would this hold on realistic payments?" is the first question an expert would ask.

## How the days would be built

| Part | Setting | Basis |
| --- | --- | --- |
| Payment sizes | A lognormal curve (a bell curve on a scale of multiples), fitted to the 2025 mean and median, up to £5bn | Published, except the £5bn |
| Small payments | Those under £10m are left out: 98% of payments, about 12% of value on the fitted curve | Judgment, for speed |
| Banks | 14, with shares read from a chart of 17 May 2006 | Published |
| Reserves | 6% of an average day's value, shared out by bank size | Published total. The split is judgment |
| Arrival times | The published curve of value submitted through the day, 06:00 to 16:20 | Published. Banks may have received the orders earlier |
| Decisions | Every 2 minutes | Published |
| Day-to-day change | Scaled so that total value varies as in 2025 | Published |
| Balance between banks | Some payments are reversed until net payers owe about 3% of the day's value | **Assumption.** I found no published figure |

The balance step is needed because payments drawn at random leave banks owing about 10% of value at the end of
the day, more than the reserves in the system. Real banks correct this by borrowing from each other.

NEXUS, LSM+, the simple rule's four versions, the ledger and the metrics do not change.

## Do the days look real?

These are checked on development days before any policies are compared. The fourth and fifth rows are used to
build the days, so they only show that the building worked. The others are a real check:

| Check | Published | Accept |
| --- | --- | --- |
| Payments of £1m or less, before small ones are left out | 94% | 92% to 96% |
| Value in payments over £1m | 97% | 96% to 98% |
| Payments under £10,000 | 56% | 52% to 60% |
| Mean, median, submission curve and daily change | As above | Within 5% of the mean and median, and 2 points of the others |
| Four largest banks' share of value | About 80% in the text, about 76% read from the chart [3] | 74% to 82% |
| Average wait per pound under LSM+ | About 27 minutes, my estimate from a chart of queued value, 2013–14 [4] | 10 to 45 minutes |

The rough trial gave about 93%, 97%, 59% and 23 minutes, so I already know these are likely to pass. The last
range is wide because some real queueing is by choice.

If a check fails, I will stop and bring it to the owner. I will not adjust the settings until it passes.

## Steps

| Step | What happens | Days |
| --- | --- | --- |
| 1. Build | A new module for these days, its settings file and its tests | None |
| 2. Check | Compare the days with the published figures, as above | 200 development days (seed 1, days 9100 to 9299) |
| 3. Choose | Run the simple rule's four versions and keep the one with the lowest mean delay, so that the rule is not handicapped by a choice made on other days | 40 of those days |
| 4. Freeze | Commit the settings, the chosen rule and the number of test days | None |
| 5. Test | Run LSM+, the rule and NEXUS on the main setting | 200 new days (base seed, days 10000 to 10199) |
| 6. Vary | Change one thing at a time, as listed below | The same days, except where shown |
| 7. Repeat | Run steps 5 and 6 again from scratch and require identical results | The same days |

The variations show how far the answer depends on the weaker assumptions:

- reserves of 4% and 9%. CHAPS turned over about 11 times the liquidity it used after Lehman Brothers failed
  [7], or roughly 9%
- a largest payment of £1bn, with the curve refitted
- net payers owing 1.5%, and no balancing at all
- V1's 20 banks and their shares
- payments down to £3m included, on 20 days

**Time:** about 4 hours of running, and no more than 8 without asking. The part with smaller payments is the
least certain, because NEXUS took one to three minutes a day there at 5-minute decisions, against a few seconds
in the main setting.

## How it will be judged

The primary outcome is the percentage cut in mean delay from the simple rule to NEXUS on the main setting, with
a 95% interval from resampling paired days. The bar and guardrail are V1's.

| Interval | Conclusion |
| --- | --- |
| Entirely above +5%, and the bank-tail guardrail holds | The solver earns its place on CHAPS-like days |
| Entirely within ±5% | The simple rule is good enough on CHAPS-like days. Prefer it there |
| Entirely below −5% | The simple rule is better. Prefer it there |
| Anything else | Inconclusive |

The variations are reported beside it and cannot change the verdict. If one would give a different conclusion, the
report says so next to the headline. NEXUS against LSM+ is reported for context.

## Gate 9

| Condition | Evidence required |
| --- | --- |
| The days match the published figures | Every check above passes on development days, and is reported again on the test days |
| The new code is right | Tests for each feature of the days, including that balancing changes only who pays whom. Faults planted in copies of the code are each caught |
| Earlier phases are undisturbed | All tests pass, and samples of earlier results still reproduce |
| The finding is reproducible and reported | Step 7 matches in every row. The result is reported whatever it shows, in RESULTS.md, the README and the paper |

## Choices the owner approved

| Choice | Approved | Alternative |
| --- | --- | --- |
| Reserves in the main setting | 6%, the published figure | 4%, as in V1. The trial favours NEXUS more there, so choosing it now would look like picking the answer |
| Small payments | Leave out those under £10m, and check down to £3m on 20 days | Include them down to £3m throughout. More complete, but many times slower |
| Banks' reactions | Leave out: banks keep their reserves and send at once | Add them, as in Phases 7 and 8. Many more hours, and only worthwhile if NEXUS passes this test |

## What this cannot show

- **How NEXUS would do on real CHAPS payments.** Only the Bank of England, or someone with its data, could test
  that.
- **Patterns nobody publishes,** such as which banks pay each other at what time, or payments with fixed deadlines.
- **What banks do about giant payments.** They may split them, borrow or arrange an offsetting payment. Here a
  giant payment simply waits, and about 3% of value is still unpaid at the close in the trial's main setting.
- **Other systems.** The euro and US systems have different members, sizes and rules.

## Sources

1. [Bank of England, payment and settlement statistics](https://www.bankofengland.co.uk/payments/payment-and-settlement-statistics), read 26 December 2026
2. [RTGS and CHAPS annual report 2021/22](https://www.bankofengland.co.uk/report/2022/rtgs-and-chaps-annual-report-2021-22)
3. [Becher, Millard and Soramäki, 2008](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2008/the-network-topology-of-chaps-sterling.pdf), pp. 10–11
4. [Bank of England, 2014](https://www.bankofengland.co.uk/-/media/boe/files/quarterly-bulletin/2014/how-has-the-liquidity-saving-mechanism-reduced-banks-intraday-liquidity-costs-in-chaps.pdf), pp. 187–188. The liquidity figures cover several payment systems, not CHAPS alone, and are set against about £280bn of CHAPS payments a day
5. [CHAPS LSM guide, 2021](https://www.bankofengland.co.uk/-/media/boe/files/payments/liquidity-saving-mechanism-user-guide.pdf), p. 15
6. Daily CHAPS values from the [Bank of England database](https://www.bankofengland.co.uk/boeapps/database/), series CPDZOW3, CPDZOW5 and CPDZOW7
7. [Benos, Garratt and Zimmerman, 2012](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2012/bank-behaviour-and-risks-in-chaps-following-the-collapse-of-lehman-brothers.pdf), p. 6
