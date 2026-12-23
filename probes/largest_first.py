"""Could a simple rule that favours large payments explain the gain? Exploratory.

"Largest first" is LSM+ with one change: dropped payments are added back largest first, not oldest
first. Runs on 40 development days that the study never uses.

    python probes/largest_first.py
"""

from dataclasses import replace
from multiprocessing import get_context

from contract import Policy, Proposal, Snapshot
from gaia.economy import draw_day
from gaia.engine import run_day
from gaia.scenario import load
from nexus.lsm import LsmPlus, _offset, _proposal
from nexus.optimizer import Nexus
from study.metrics import measure
from study.report import mean, span
from study.runner import ROOT
from study.stats import difference, reduction

DAYS = range(20, 60)


class LargestFirst:
    policy_id = "largest first"

    def propose(self, snapshot: Snapshot) -> Proposal:
        queue = snapshot.queue
        kept, dropped, balance = _offset(snapshot)
        waiting = sorted(dropped, key=lambda k: (-queue[k].amount, k))
        while True:
            fits = (k for k in waiting if queue[k].amount <= balance[queue[k].sender])
            k = next(fits, None)
            if k is None:
                return _proposal(snapshot, self.policy_id, kept, ())
            balance[queue[k].sender] -= queue[k].amount
            balance[queue[k].receiver] += queue[k].amount
            kept.append(k)
            waiting.remove(k)


ARMS: dict[str, type[Policy]] = {"LSM+": LsmPlus, "Largest first": LargestFirst, "NEXUS": Nexus}


def one_day(index: int) -> dict[str, tuple[float, float]]:
    s = replace(load(ROOT / "scenarios" / "base.toml"), seed=1)
    day = draw_day(s, index)
    found = {}
    for name, make in ARMS.items():
        run = run_day(
            day.opening,
            day.obligations,
            s.decision_times,
            s.day_seconds,
            make(),
            audit_every_step=False,
        )
        if any(d.receipt and not d.receipt.accepted for d in run.decisions):
            raise RuntimeError(f"the ledger rejected {name} on day {index}")
        m = measure(run.ledger.journal, day.opening.reserves, s.day_seconds)
        assert m.delay is not None and m.bank_tail is not None
        found[name] = m.delay, m.bank_tail
    return found


if __name__ == "__main__":
    with get_context("spawn").Pool() as pool:
        days = pool.map(one_day, DAYS, chunksize=1)
    delay = {a: [d[a][0] for d in days] for a in ARMS}
    tail = {a: [d[a][1] for d in days] for a in ARMS}
    for a in ARMS:
        print(f"{a}: mean D {mean(delay[a]):.4f}, bank tail {mean(tail[a]):.4f}")
    for a, b in (("LSM+", "Largest first"), ("Largest first", "NEXUS"), ("LSM+", "NEXUS")):
        cut, change = reduction(delay[a], delay[b]), difference(tail[a], tail[b])
        print(f"{a} → {b}: cut {span(cut)}, tail {span(change, 2, ' points')}")
