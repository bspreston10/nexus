# Architecture

Policies receive an immutable snapshot and return a proposal. Only the ledger can change a balance.

```
economy ──▶ engine ──snapshot──▶ policy
              │                    │
              ▼                    │
            ledger ◀──proposal─────┘
              │
              ▼
            journal ──▶ audit, rebuild, metrics
```

| Module | Job |
| --- | --- |
| `contract` | Types shared by both sides: `Obligation`, `Snapshot`, `Proposal`, `Receipt`, `Policy` |
| `contract.trades` | The same for bond trades: `Trade`, `TradeSnapshot`, `TradePolicy` |
| `gaia.scenario` | Settings from TOML. Every value must be present |
| `gaia.economy` | Draws a day's trades and opening balances from separate seeded streams |
| `gaia.engine` | Runs events in a fixed order and calls the policy |
| `gaia.ledger` | Checks requests and posts them, or rejects them without effect |
| `gaia.credit` | When banks borrow and repay, if credit is switched on. The ledger enforces the limits |
| `gaia.collateral` | Bonds that back central bank loans: what each bank has, the haircut and how long they take to move |
| `gaia.securities` | A separate ledger for bond trades, its checks, and the loop that runs a day of them |
| `gaia.journal` | Double-entry records, legal status changes, saving, loading and rebuilding |
| `gaia.audit` | Checks accumulated balances against each other and against unpaid payments |
| `nexus.fifo` | FIFO. Proposes an ordered list |
| `nexus.lsm` | LSM and LSM+. Propose a simultaneous batch |
| `nexus.swap` | The simple rule that challenges NEXUS. Proposes a simultaneous batch, with no solver |
| `nexus.optimizer` | NEXUS. Runs LSM+, then two solver stages, and proposes the best batch found |
| `nexus.trades` | Bond trades: one by one, the simple rule for batches, and NEXUS for money and bonds at once |
| `study.runner` | Runs every policy on the same days, resumes after an interruption, saves results and the manifest |
| `study.metrics` | Works out a day's metrics from its journal alone |
| `study.stats` | Intervals from resampling days, and the decision rule |
| `study.report` | Writes `summary.md` from the saved files |
| `study.challenge` | Chooses a simple rule, then tests NEXUS against it |
| `study.reaction` | Banks' costs, and the search for reserve levels no bank wants to leave |
| `study.reaction_study` | Runs that search for each policy, then the test at the frozen levels |
| `study.reaction_retest` | Runs the second test, with more days to choose and check levels |
| `study.holding` | Payments with urgency, and banks that hold the least urgent back |
| `study.holding_study` | Runs the search and the test of holding back |
| `study.chaps` | Days built from published CHAPS figures, and one day under one policy |
| `study.chaps_study` | Checks those days against the published figures, chooses the simple rule, then runs the test |
| `study.limits` | CHAPS-like days with corrected sizes, mixtures of the two kinds of day, splitting, and the lowest possible delay |
| `study.limits_study` | Runs the tests of what limits settlement, the mixtures and the map |
| `study.credit` | One day with credit, what was borrowed, and the least credit that could do the same |
| `study.credit_study` | Runs the tests of what credit buys |
| `study.collateral` | One day with bonds to pledge, what was set aside, and what the lender could lose |
| `study.collateral_study` | Runs the tests of how fast collateral can move |
| `study.securities` | Draws days of bond trades and runs one day one way |
| `study.securities_study` | Runs the tests of settling bond trades one by one or together |
| `study.shocks` | Stops credit, raises haircuts or fails dealers on a day of bond trades, and measures the damage |
| `study.shocks_study` | Runs the tests of failures and lost credit |
| `study.demo` | Runs one day of each kind and compares it with the saved test |
| `study.chart` | Draws the chart in the README from the saved results |

`gaia` and `nexus` may import `contract`, never each other. A test enforces this. `study` may import
all three. `probes/` holds exploratory scripts that nothing else depends on.

FIFO RTGS and FIFO at decision times are the same policy on different clocks. `rtgs_times` in
`gaia.engine` gives the first a decision after every release, which is the only event that can
unblock a queue. All other policies use the scenario's decision times.

## Contracts

- **Version** is the number of journal records. Any new event makes an older snapshot stale, so a
  replayed proposal is always rejected.
- **Commit checks** run in this order: open, version, authority, mode, non-empty, unique, known,
  eligible, funded. The first failure is the reason returned.
- **Ordered** batches must fund every step. **Simultaneous** batches must leave every bank at or
  above zero at the end. Each payment keeps its own postings either way.
- **Rejections** append nothing to the journal. The engine logs them separately.
- **Errors, not rejections:** time running backwards, or a record that would break the books, raises
  an exception because it can only be a defect.
- **Same instant:** recognitions, releases, decision and commit, cutoff. Payment ID breaks ties.

## How NEXUS decides

1. Run LSM+. If it pays the whole queue, stop.
2. Ask the solver (OR-Tools CP-SAT) for the payable batch that settles the most value.
3. If that is proven best, ask for the batch with the most value × waiting time that settles at
   least as much.
4. After each stage, recheck the batch in exact integers and keep it only if it beats the best so
   far. If the solver runs out of work, the best so far stands.

Each proposal records the value reached and an upper bound on what any batch could settle. The two
are equal only when the batch is proven best. The waiting-time total has its own bound.

An answer that cannot be right, such as "impossible" when LSM+ has a valid batch, raises
`SolverError` and stops the run.

## Payment states

`recognized → eligible → settled → final`, or `residual` if unpaid at cutoff.

Release is the event that makes a payment eligible. "Selected" (clearing) exists only as a proposal
in the decision log, because it moves no money. Settlement and finality are separate journal
records, posted together in V1.

## Entries for a payment of 10 from Bank A to Bank B

Customer Alpha banks at A and buys from customer Beta, who banks at B.

| Step | Alpha | Bank A | Bank B | Beta | Central bank |
| --- | --- | --- | --- | --- | --- |
| Recognition | Dr goods, Cr trade payable | | | Dr trade receivable, Cr sales | |
| Release | Dr payment in transit, Cr deposit | Dr deposits, Cr interbank payable | Dr interbank receivable, Cr pending credit | | |
| Settlement | Dr trade payable, Cr payment in transit | Dr interbank payable, Cr reserves | Dr reserves, Cr interbank receivable; Dr pending credit, Cr deposits | Dr deposit, Cr trade receivable | Dr A's reserve account, Cr B's |

If credit is switched on, a loan of 4 to Bank A posts these entries. Repayment reverses them:

| Lender | Bank A | Lender's books | Central bank, if a bank lends |
| --- | --- | --- | --- |
| Central bank | Dr reserves, Cr borrowing from the central bank | Dr loans to banks, Cr A's reserve account | |
| Bank C | Dr reserves, Cr borrowing from banks | Dr lending to banks, Cr reserves | Dr C's reserve account, Cr A's |

Only central bank loans change total reserves. A loan and the payment it is for are posted together or not at all. A loan
unpaid at cutoff stays on the books.

If loans must be backed, each bank also starts with bonds, paid for by long-term funding. They stay on its books, at one
of four places:

| Step | Bank A |
| --- | --- |
| Bonds sent to be pledged | Dr bonds sent, Cr bonds |
| They arrive | Dr bonds pledged, Cr bonds sent |
| Bonds asked for back | Dr bonds returning, Cr bonds pledged |
| They arrive | Dr bonds, Cr bonds returning |

Only bonds pledged back a loan, at their price less the haircut. The ledger refuses a central bank loan, or a request
for bonds back, that would leave a loan without enough.

Bond trades have a ledger of their own, which shares only the journal. A buyer and a seller of bonds worth 10 post:

| Step | Buyer | Seller | Central bank | Depository |
| --- | --- | --- | --- | --- |
| Agreed | Dr bonds due in, Cr money owed | Dr money due in, Cr bonds owed | | |
| Settled | Dr bonds, Cr money; Dr money owed, Cr bonds due in | Dr money, Cr bonds; Dr bonds owed, Cr money due in | Dr buyer's account, Cr seller's | Dr held for seller, Cr held for buyer |

Any automatic loan or repayment is posted in the same record as the trades it is for. Nobody may end short of money or
of any bond, and every loan must be backed by the borrower's bonds, less the haircut.

Three things can go wrong, and each is recorded in the journal. If credit stops or the haircut changes, nothing moves:
loans already made stand, even above the new limit, but may not grow. If a participant fails, its unsettled trades are
cancelled by reversing what was posted when they were agreed. After that it can neither pay nor deliver. Its money, bonds
and loan stay where they are.

At cutoff an unpaid payment posts nothing. Its release entries remain as the residual claim.

Modeling assumptions:

- Release makes A's debt to B unconditional. Real legal and accounting treatment can differ.
- The seller's cost of goods is left out.
- All customers of one bank are one entity, holding goods equal to their opening loans.
- Loans are each bank's balancing item. The central bank's securities equal total reserves, and
  their issuer is not modeled.

## A study run

`scenarios/study.toml` lists the scenarios and days. Finished days go to `runs/<name>/`, which Git
ignores. The finished run goes to `results/<name>/`:

| File | Holds |
| --- | --- |
| `days.csv` | One row per scenario, day and policy, with fingerprints of the inputs and the journal |
| `manifest.json` | Every setting, the days, the package versions, and hashes of the source and `days.csv` |
| `timing.json` | Decision times. They vary between runs, so they are kept apart |
| `summary.md` | Generated tables |

`python -m study verify NAME` reruns the days from the manifest alone and compares every value in
`days.csv`.

## Reproducibility

`Day.fingerprint` identifies a day's inputs and `journal.fingerprint` identifies its outcome. Both
are SHA-256 over canonical JSON. Payment amounts pass through floating-point math before rounding,
so another platform or NumPy version could draw different inputs. Compare input fingerprints before
comparing results.
