# Plan: does NEXUS still win when banks hold payments back?

**Approved by the owner on 25 December 2026, with the recommended choices.** Choices made along the way are
D-38 and later in [DECISIONS.md](DECISIONS.md). Results so far are in [RESULTS.md](RESULTS.md). "The simple
rule" is the one chosen in Phase 5.

## Question

So far every bank sends each payment the moment it arrives. Real banks can hold some back, to keep money for
payments that matter more. That slows everyone, because money one bank pays out is what the next one pays
with. Does NEXUS still beat the simple rule once banks do this?

## Payments need different urgency

Until now a day's wait has cost the same for every payment. **On that basis the study would be empty.** The
queue already waits for money on a bank's behalf, so holding back only adds delay. In a quick trial, all
seven ways of holding back that I tried cost the bank more, by 3% to 66%.

In the literature the reason to hold back is urgency.
[Galbiati and Soramäki (2010)](https://www.bankofengland.co.uk/-/media/boe/files/working-paper/2010/liquidity-saving-mechanisms-and-bank-behaviour.pdf)
give each payment an urgency drawn evenly from 0 to 1, and each bank holds everything below a level it
chooses (pp. 8–9). They find that banks hold back more than is good for the whole system (p. 16).
[Martin and McAndrews (2008)](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr282.pdf)
show that a queueing mechanism can even leave banks worse off in some conditions, by removing reasons to pay
early (p. 2).

I tried their urgency under the simple rule, at V1's 4% reserves. A bank holds its least urgent payments and
sends them when the last hour begins:

| Held back | One of the 3 largest banks does it: change in its own cost | Every bank does it: change in total cost |
| --- | --- | --- |
| Least urgent quarter | −12% (−15 to −8) | +2% |
| Least urgent half | −10% (−14 to −4) | +21% |
| Least urgent three quarters | +26% (+14 to +41) | +55% |

For the least urgent quarter, a mid-sized bank gains about as much (12%) and a small one less (5%). So
holding back can pay for one bank and hurt when all do it, which economists call a prisoner's dilemma. The
question is real, and its answer is not obvious.

*These are exploratory figures for the simple rule only, from throwaway scripts. This trial used 60
development days. The equal-urgency one above used about 40, at the lower reserves from Phase 7. I have not
tried NEXUS, so I do not know how it responds.*

## How banks decide

- **Choice.** Each bank picks the share of its payments to hold: the least urgent 0, 10, 25, 50 or 75%. It
  sends them when the last hour begins, and anything that arrives after that at once.
- **Cost.** `own outgoing payments × urgency × days waited`. **Waiting counts from the payment's arrival,**
  not from when the bank sends it. The existing delay figure counts from sending, so with it, holding back
  would look like an improvement.
- **Reserves stay at V1's 4%** for every policy. This tests one reaction at a time, and the price of reserves
  then plays no part.
- **Groups** are as before: the 3 largest banks, the next 5 and the other 12.
- **Settled** means that no single bank could cut its own cost by more than 3% by moving one step alone. The
  limit was 1% for reserves. Here the steps are bigger and one bank's cost varies much more from day to day,
  so a 1% limit could not be checked for NEXUS in a sensible time.
- **The policies do not change,** and neither sees urgency.

## Steps

| Step | What happens | Time |
| --- | --- | --- |
| 1. Build | Add urgency, holding back and the new cost, with tests | No long runs |
| 2. Simple rule | Find its settled choices from two starting points, nobody holding and everybody holding half, on 1,000 development days. **If it settles from neither, stop and report** | About 1 hour |
| 3. NEXUS | The same on 100 of those days. Measure how much the results vary | About 2 to 4 hours |
| 4. Freeze | Commit every settled choice and the number of test days. If 200 days would leave NEXUS's one-bank savings uncertain by more than about ±3 points, propose more days and ask | Minutes |
| 5. Test | New days: 2,000 to check the simple rule, first. If it fails, stop. Then 200 to compare costs and check NEXUS. On those 200, also run both policies with nobody holding back | About 3 to 5 hours |
| 6. Repeat | Run step 5 again and require identical results | The same again |

**Total: about 9 to 15 hours,** depending mainly on whether the two starting points end in the same place. I
stop and ask if it would pass 16. If they end in different places, both are tested and the conclusion must
hold for every pairing. If a policy settles from only one, that outcome is tested and the other is reported
as unsettled.

## How it will be judged

**Primary outcome: delay weighted by value and urgency, counted from arrival.** It is all banks' costs added
together, on V1's scale of 0 (instant) to 1 (nothing settled). Each policy is measured at its own settled
choices. The interval, the 5% bar and the comparison with the simple rule are as before.

| Interval for NEXUS's cut in that delay | Conclusion |
| --- | --- |
| Entirely above +5%, and the bank-tail guardrail holds | The gain survives holding back |
| Entirely within ±5% | Holding back leaves no material gain. Prefer the simple rule |
| Entirely below −5% | NEXUS is worse once banks hold back |
| Anything else, or a failed 3% check | Inconclusive |

The guardrail is that the same delay at the worst-served tenth of banks may not rise by more than 2 points.
Reported beside the result, without a test attached:

- **what holding back costs under each policy:** its settled outcome against the same days with nobody holding
- how much each group holds back, and which groups lose
- the same comparison with every payment counted as equally urgent

**What I expect.** Banks will probably hold back under both policies. NEXUS may lose more from it, because
its advantage is choosing well from the queue, and holding back leaves it less to choose from. I expect a gain
smaller than Phase 5's 16.5%, and cannot say whether it stays above 5%.

## Gate 8

| Condition | Check |
| --- | --- |
| The costs are right | A hand-worked day matches. A separate calculation from the journal agrees on random days. Waiting counts from arrival, also for held payments |
| Holding back is right | Every held payment is sent at the start of the last hour, none is lost, and nobody holding back reproduces the unchanged day exactly |
| Choices are settled | On the test days no one-bank move saves more than 3% on average, for the simple rule and NEXUS. A failure is reported and makes the result inconclusive |
| Earlier phases are undisturbed | All tests pass, and samples of earlier results still reproduce |
| The finding is reproducible and reported | Step 6 matches in every row. The result is reported whatever it shows |

As in Phase 7, faults are planted in copies of the new code, and the tests must catch each one.

## Changes to the code

A plan file in `scenarios/` and one module in `src/study/`, with its tests. It reuses the existing search.
Payments already carry separate arrival and sending times, so the economy, ledger and policies do not
change. Urgency gets its own random stream, so existing days stay as they are. No new dependency.

## Choices the owner approved

The plan above assumes the first option in each row.

| Choice | Approved | Alternative |
| --- | --- | --- |
| Reserves | Fixed at 4% | Banks choose reserves and holding together. Closer to reality, but the search grows several times over |
| Settled limit | 3%, with NEXUS checked on 200 days | 2%, checked on 400 days. Stricter, and about 4 to 8 hours more |
| LSM+ | Left out, because the verdict does not depend on it | Included for context, about 2 hours more |

## What this cannot show

- **Splitting payments,** or cleverer holding, such as waiting for a particular bank to pay first.
- **What urgency is really like.** It is an assumption taken from one published model, and it is unrelated to
  a payment's size here.
- **What a real system allows.** CHAPS requires its larger members to have settled 50% of value by 12:00, 75%
  by 15:00 and 90% by 17:00 on average
  ([Reference Manual](https://www.bankofengland.co.uk/-/media/boe/files/payments/chaps/chaps-reference-manual.pdf),
  Table A in section 36). Nothing limits holding back here.
- **Whether telling the policy about urgency would help.** Banks would then have a reason to exaggerate it,
  which is a separate question.
