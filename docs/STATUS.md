# Status

**Phase 1 (GAIA and the ledger): built, Gate 1 passed, awaiting the owner's sign-off.**

| Gate 1 condition | Evidence |
| --- | --- |
| No violations in 10,000 random event sequences | `tests/test_gate1.py`: 341,004 events. Every outcome and balance matched a separate model, and the books were audited after each event |
| Rejected commits change nothing | Checked on every rejection in the same run, and case by case in `tests/test_ledger.py` |
| Replay gives an identical journal | Same journal fingerprint on a second run of every sequence, and across processes in `tests/test_engine.py` |
| Balances rebuild from the journal | Rebuilt from the saved text, both with and without GAIA's code |

Eight bugs planted in copies of the ledger were all caught, by the quick tests and by the gate.

A full base-case day (about 2,000 payments) takes about 0.1 s, or 4–6 s with the books audited after
every event.

**Not built:** settlement policies, optimizer, experiment runner and metrics. No research result
exists yet.

**Next:** Phase 2, the FIFO, LSM and LSM+ baselines, once approved.
