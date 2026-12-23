# Status

**Phase 3 (the NEXUS optimizer): built, Gate 3 passed, awaiting the owner's sign-off.**
Phases 1 (GAIA and the ledger) and 2 (FIFO, LSM and LSM+) were signed off on 23 December 2026.

| Gate 3 condition | Evidence |
| --- | --- |
| Value and waiting-time totals match enumeration | `tests/test_gate3.py`: 1,000 random queues of up to 12 payments, all matched and all proven. NEXUS settled more than LSM+ in 338 and the tie-break mattered in 115 |
| Every forced timeout falls back safely | Same queues, solved again with no work allowed and with a random sliver of it. Every answer was payable, at least as good as LSM+, and never claimed a false proof |
| At least 95% of full-size decisions proven optimal | 932 of 960 (97.1%) over eight development days, so NEXUS need not be called time-limited so far |

**The 97.1% is an average.** The hardest day reached 107 of 120 (89%). Where there was no proof, the
batch was within 0.00002% of the most that could be settled. The share must be measured again on the
study's own days, and the time-limited label applied if it falls below 95%.

**A solver fault was found and avoided.** The newest OR-Tools release gave wrong answers on about 1%
of full-size queues, which the 1,000 small queues did not reveal. NEXUS now uses an older release
and stops if an answer cannot be right. A second solver, HiGHS, checked every full-size decision. It
confirmed 917 of the 932 proofs, ran out of time on the other 15 and contradicted none. See D-16 to
D-20 in [DECISIONS.md](DECISIONS.md).

**Other checks**

- NEXUS passes the same ledger tests as the other policies: full days audited after every event,
  with no rejected proposals and identical replays.
- Twelve bugs planted in copies of the optimizer were each caught. One got through at first because
  the gate's payments had all waited about equally long. The gate now varies the waits widely.
- Gates 1 and 2 still pass.

A full-size day takes NEXUS between 2 and 67 seconds. The slowest decision took about 8 seconds,
with other work running on the same machine.

**Not built:** the experiment runner and metrics, including the count of how often a payment is
passed by a newer one, which the spec requires. No research result exists yet.

**Next:** Phase 4, once approved. D-13 in [DECISIONS.md](DECISIONS.md) needs the owner's answer
before its pilot.
