# Status

**Phase 4 (the experiments): finished, Gate 4 passed, awaiting the owner's sign-off.** Phases 1
(GAIA and the ledger), 2 (FIFO, LSM and LSM+) and 3 (NEXUS) were signed off on 23 December 2026.

| Gate 4 condition | Evidence |
| --- | --- |
| A saved manifest reproduces identical outputs | `python -m study verify evaluation` repeated all 2,000 scenario-days. All 10,000 rows matched, journals included |
| Primary result, interval, guardrail and limits are reported | [RESULTS.md](RESULTS.md) |

**Other checks**

- Gates 1 and 2 still pass on the final code. The rerun of Gate 3 has not finished yet.
- The headline cut, bank tail and intervals were recomputed from `days.csv` by separate code with
  other random draws. The estimates were identical and the intervals agreed to within 0.05 points.
- `verify` could have passed on rows left by an earlier check. The evaluation's repeat started from
  an empty folder. Now a successful check clears its folder, and a test shows that one changed value
  is caught.

**Next:** nothing is approved beyond Phase 4. The most useful follow-up would be a stronger simple
rule to challenge NEXUS (see [RESULTS.md](RESULTS.md#could-a-simpler-rule-do-as-well-exploratory)).
