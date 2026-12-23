# Status

**Phase 2 (FIFO, LSM and LSM+): built, Gate 2 passed, awaiting the owner's sign-off.**
Phase 1 (GAIA and the ledger) was signed off on 23 December 2026.

| Gate 2 condition | Evidence |
| --- | --- |
| Hand-worked cases match | 13 cases in `tests/test_baselines.py`, settled through the real ledger. They include the three-bank example, separate groups of banks and queue retries |
| LSM matches the best order-respecting batch on small queues | `tests/test_gate2.py`: 10,000 random queues of up to 10 payments, against a list of every such batch |
| FIFO and LSM+ follow their rules | Same queues. FIFO reaches the furthest state possible by single payments. LSM+ matches a literal version of its rule |
| Policies pass the same ledger tests | Three simulated days each, audited after every event, with no rejected proposals and identical replays |

Renumbering the banks, or adding an unconnected group of banks, never changed a result. Eight bugs
planted in copies of the policies were each caught by the hand-worked cases, the gate or both.

The Gate 2 queues also show that the policies can differ: LSM settled more than FIFO in 1,689 of
them, LSM+ more than LSM in 2,043, and the best possible batch more than LSM+ in 2,667. These tiny
queues are artificial, so the counts say nothing about the size of any gain on a realistic day.

Gate 1 still passes: 10,000 random event sequences (341,004 events) with no violations, rejected
commits without effect, identical replays, and balances rebuilt from the journal alone.

A base-case day of about 2,000 payments takes about 0.1 s per policy, or 1 s for FIFO RTGS, which
decides after every release. Auditing after every event adds several seconds.

**Not built:** the NEXUS optimizer, experiment runner and metrics. No research result exists yet.

**Next:** Phase 3, the NEXUS optimizer, once approved. D-13 in [DECISIONS.md](DECISIONS.md) also
needs the owner's answer before the Phase 4 pilot.
