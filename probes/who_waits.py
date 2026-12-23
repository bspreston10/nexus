"""Who waits longer under NEXUS than under LSM+? Exploratory: designed after the results were seen.

Repeats the first 40 base-case evaluation days and checks each journal against the saved one.

    python probes/who_waits.py
"""

from multiprocessing import get_context

import numpy as np

from gaia.economy import draw_day
from gaia.engine import run_day
from gaia.journal import Kind, fingerprint
from nexus.lsm import LsmPlus
from nexus.optimizer import Nexus
from study.runner import ROOT, read_rows, scenarios

DAYS = range(1000, 1040)
ARMS = {"LSM+": LsmPlus, "NEXUS": Nexus}
TENTHS = 10

type Day = tuple[np.ndarray, np.ndarray, np.ndarray]


def one_day(index: int) -> Day:
    """By policy: each bank's D, each size group's (D, share settled), and every payment's
    (seconds waited, whether settled).
    """
    s = scenarios(ROOT / "scenarios" / "study.toml")["base"]
    saved = {
        r["policy"]: r["journal"]
        for r in read_rows(ROOT / "results" / "evaluation" / "days.csv")
        if r["scenario"] == "base" and int(r["day"]) == index
    }
    day = draw_day(s, index)
    amount = np.array([o.amount for o in day.obligations], float)
    sender = np.array([o.sender for o in day.obligations])
    size = np.argsort(np.argsort(amount)) * TENTHS // len(amount)
    banks, sizes, payments = [], [], []
    for name, make in ARMS.items():
        journal = run_day(
            day.opening,
            day.obligations,
            s.decision_times,
            s.day_seconds,
            make(),
            audit_every_step=False,
        ).ledger.journal
        if fingerprint(journal) != saved[name]:
            raise RuntimeError(f"day {index}, {name} differs from the saved evaluation")
        when: dict[Kind, dict[str, int]] = {Kind.RELEASE: {}, Kind.SETTLEMENT: {}}
        for record in journal:
            if record.kind in when:
                when[record.kind] |= {pid: record.time for pid, _ in record.transitions}
        ids = [o.payment_id for o in day.obligations]
        released = np.array([when[Kind.RELEASE][pid] for pid in ids], float)
        settled = np.array([pid in when[Kind.SETTLEMENT] for pid in ids])
        ended = [when[Kind.SETTLEMENT].get(pid, s.day_seconds) for pid in ids]
        waited, possible = np.array(ended) - released, s.day_seconds - released
        by_bank = [np.bincount(sender, amount * x, s.banks) for x in (waited, possible)]
        banks.append(by_bank[0] / by_bank[1])
        by_size = [np.bincount(size, x, TENTHS) for x in (waited, possible)]
        share = np.bincount(size, settled, TENTHS) / np.bincount(size, minlength=TENTHS)
        sizes.append(np.column_stack((by_size[0] / by_size[1], share)))
        payments.append(np.column_stack((waited, settled)))
    return np.array(banks), np.array(sizes), np.array(payments)


if __name__ == "__main__":
    with get_context("spawn").Pool() as pool:
        days = pool.map(one_day, DAYS, chunksize=1)
    change = np.array([banks[1] - banks[0] for banks, _, _ in days])
    print(f"bank-days with a higher D under NEXUS: {(change > 0).mean():.1%}")
    print(f"  by more than 2 points: {(change > 0.02).mean():.1%}, most: {100 * change.max():.1f}")
    mean_change = change.mean(axis=0)
    print(f"mean change by bank, points: {100 * mean_change.min():.1f} to ", end="")
    print(f"{100 * mean_change.max():.1f}")
    changed = np.array(
        [
            [
                (p[1, :, 0] > p[0, :, 0]).mean(),
                (p[1, :, 0] < p[0, :, 0]).mean(),
                (p[0, :, 1] > p[1, :, 1]).mean(),
                (p[1, :, 1] > p[0, :, 1]).mean(),
            ]
            for _, _, p in days
        ]
    ).mean(axis=0)
    print("payments slower {:.1%}, faster {:.1%}".format(*changed[:2]))
    print("settled only by LSM+ {:.1%}, only by NEXUS {:.1%}".format(*changed[2:]))
    print("size tenth, smallest first: D under LSM+, NEXUS; share settled under LSM+, NEXUS")
    for k, ((d0, s0), (d1, s1)) in enumerate(
        np.array([sizes for _, sizes, _ in days]).mean(axis=0).transpose(1, 0, 2), 1
    ):
        print(f"  {k}: {d0:.3f}, {d1:.3f}; {s0:.1%}, {s1:.1%}")
