# Decisions

D-1 to D-8 were approved by the owner on 23 December 2026 after the Phase 0 review.

| ID | Decision | Alternative | Why |
| --- | --- | --- | --- |
| D-1 | Primary outcome is value-weighted delay | Value completed by cutoff | If every bank can fund its net payments for the day, a final batch settles everything, so all batch policies tie at 100% |
| D-2 | Primary comparator is LSM+ | Documented LSM | Against LSM alone, NEXUS would get credit for merely skipping the queue |
| D-3 | LSM+ and NEXUS may skip queue order | Strict order for all | Under strict order LSM is already optimal ([proof](RESEARCH.md#why-queue-order-decides-the-result)), leaving nothing to test |
| D-4 | Submit the better of LSM+ and NEXUS | Fall back only on solver failure | An empty batch is always valid, so "no valid incumbent" would never trigger |
| D-5 | 5% improvement; 2-point guardrail | Other figures | Judgment, not taken from the literature |
| D-6 | Base case of 20 banks, 4% reserves, 5-minute decisions | Another system's profile | Deliberately scarcer than CHAPS (see [RESEARCH.md](RESEARCH.md)) |
| D-7 | Defer periodic net settlement | A fifth policy | It needs its own legal and accounting model |
| D-8 | Build one phase at a time | Phases 1 and 2 together | Ledger errors surface before anything depends on them |

## Made during Phase 1

Reversible choices, open to the owner's objection.

| ID | Decision | Why |
| --- | --- | --- |
| D-9 | Customer deposits are set to cover each day's purchases | Otherwise deposits could block a payment depending on earlier settlements, and policies would no longer face the same payments. Policies cannot see deposits |
| D-10 | Payment is instructed at the moment of sale | Simplest process that still keeps recognition and release separate. The types allow a gap |
| D-11 | Bank sizes set the reserve split, before daily shocks | Reserves are committed before the day's payments are known |
| D-12 | The gate checks the ledger against a separate model in the tests | Comparing the ledger with its own replay would miss a rule that is wrong both times |

## Made during Phase 2

| ID | Decision | Why |
| --- | --- | --- |
| D-14 | Queue order is release time, then payment ID | Simultaneous releases need a fixed order. IDs carry no economic meaning |
| D-15 | After each addition, LSM+ starts again from the oldest dropped payment | This is the literal reading of "oldest first, until none fits". The code reaches the same result faster, and the gate compares the two |

## Open

| ID | Question | Needed by |
| --- | --- | --- |
| D-13 | Confirm the provisional values marked `*` in `scenarios/base.toml`: mean payment, amount spread (1.5), daily shock (0.5) and equity share. Phase 0 approved the shape of these draws but not the numbers | Before the Phase 4 pilot |
