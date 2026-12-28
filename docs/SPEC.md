# Specification

Approved requirements for V1. Reasons are in [DECISIONS.md](DECISIONS.md), interfaces and
accounting in [ARCHITECTURE.md](ARCHITECTURE.md), prior work in [RESEARCH.md](RESEARCH.md), and
progress in [STATUS.md](STATUS.md).

## Question

Does choosing payments by optimization settle them sooner, at the same reserves, than simple rules
do, without concentrating delay on a few banks or needing too much computation?

- **Hypothesis:** in the base case, NEXUS cuts value-weighted delay by at least 5% relative to
  LSM+, without breaching the bank-tail guardrail.
- **Strongest competing explanation:** the gain comes from letting payments skip the queue, which a
  simple rule achieves without an optimizer.
- V1 isolates coordination. It says nothing about tokenization, interoperability or
  decentralization, and its results do not transfer to CHAPS or any real system.

## Economy and ledger

- One currency, one central bank, configurable commercial banks. Integer minor units.
- Reserves are prefunded. No intraday credit, fees, overdrafts or issuance during a day. (Phase 11 adds
  [credit](PLAN_CREDIT.md) as an option. It is off everywhere else.)
- Every affected entity's books balance at every step. Each bank's reserves equal the central
  bank's liability to it.
- Obligation, instruction, clearing, settlement and finality are distinct.
- Policies see only released, unpaid payments and current reserves.
- The ledger rechecks version, authority, status, uniqueness and funding at commit. A rejected
  batch has no effect, and no payment posts twice.
- Balances and statuses can be rebuilt from the journal alone.

## Policies

| Policy | Rule |
| --- | --- |
| FIFO RTGS | Each bank pays its oldest payment first. An unfunded one blocks those behind it. Queues are retried after every receipt, in bank order, until nothing moves |
| FIFO at decision times | The same rule, run only at decision times |
| LSM | Start with every queued payment. While any bank would end below zero, drop that bank's newest payment. Post the rest simultaneously |
| LSM+ | Run LSM, then add back any dropped payment that still fits, oldest first, until none fits |
| NEXUS | Maximize value settled, then value × waiting time among the best batches, subject to every bank ending at or above zero |

NEXUS also follows these rules:

- One solver thread, a fixed seed, and a limit on work rather than clock time.
- Record the incumbent, bound and gap. Only a closed gap may be called optimal.
- Compute LSM+ first. Submit the NEXUS batch only if it settles more value, or equal value that has
  waited longer.
- Count how often each payment is passed by a newer one from the same bank. Report the maximum and
  the share passed 10 or more times.

LSM leaves out four CHAPS features: the bilateral cycle, the 500-payment cap, bank limits and the
urgent stream.

## Experiment

**Primary outcome.** Value-weighted delay, with release time r, settlement time s and cutoff T:

```
D = Σ a·(min(s, T) − r) / Σ a·(T − r)
```

Unpaid items count as delayed until T. D runs from 0 (instant) to 1 (nothing settled) and is
undefined when nothing was due.

| Comparison | Isolates |
| --- | --- |
| FIFO RTGS vs FIFO at decision times | Cost of waiting for the next decision |
| FIFO at decision times vs LSM | Gain from simultaneous posting |
| LSM vs LSM+ | Gain from skipping queue order |
| LSM+ vs NEXUS | Gain from exact selection (primary) |

The base case is [`scenarios/base.toml`](../scenarios/base.toml). Each of these varies separately:

| Setting | Values besides the base case |
| --- | --- |
| Total reserves, share of expected daily value | 2, 6, 8 and 12% |
| Reserve split | Equal; concentrated |
| Minutes between decisions | 1, 2, 10 and 30 |
| Banks | 10 and 30 |
| Bank sizes, daily shocks, arrival times | More and less concentrated; larger shocks; late inflows |

| Secondary metric | Definition |
| --- | --- |
| Value completion | Value settled by cutoff ÷ all valid value due |
| Count completion | Payments settled by cutoff ÷ all valid payments due |
| Residual value | Value due but unpaid at cutoff |
| Bank tail | Mean D of the worst 10% of sending banks |
| Lowest budget | Smallest tested reserve level that meets a target D fixed after the pilot. Report it when a higher level misses a target that a lower one met |
| Reserve use | Committed: opening total. Drawn: sum of each bank's largest fall below its opening balance |
| Computation | 95th-percentile decision time, fallback rate, share proven optimal |

**Uncertainty.** The unit is one simulated day, paired across policies. Thirty pilot days set the
sample size and target D, then are discarded. The final run uses a fixed 200 to 1,000 new days. The
estimate is the percentage reduction in mean D, with a 95% interval from resampling paired days,
aiming for ±2.5 points or tighter.

| Interval for NEXUS vs LSM+ | Conclusion |
| --- | --- |
| Entirely above +5% | Material improvement, if the guardrail holds |
| Entirely within ±5% | No material difference |
| Entirely below −5% | Material harm |
| Anything else | Inconclusive |

**Guardrail.** The bank tail may not worsen by more than 2 percentage points of D, judged at the
upper end of its 95% interval. All other comparisons are descriptive.

## Gates

A failed gate stops the project. Each phase also needs the owner's approval.

| Gate | Pass condition |
| --- | --- |
| 1. GAIA | No violations in 10,000 random event sequences. Replay gives an identical journal. Balances rebuild from the journal |
| 2. Baselines | All hand-worked cases match, including the three-bank example, separate groups of banks and queue retries. LSM matches the best order-respecting batch on small queues |
| 3. NEXUS | Value and waiting-time totals match enumeration on 1,000 random queues of up to 12 payments. Every forced timeout falls back safely. If under 95% of full-size decisions are proven optimal, NEXUS is described as time-limited |
| 4. Research | A saved manifest reproduces identical outputs. Primary result, interval, guardrail and limits are reported, whatever the finding |

Out of scope for V1: machine learning, live assets, blockchain, advanced cryptography, dashboards
and periodic net settlement.
