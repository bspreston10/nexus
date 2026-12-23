"""Gate 1: random event sequences, many of them hostile, checked against a separate model.

`Model` predicts every receipt and balance using its own few lines of arithmetic. It shares no
settlement code with the ledger, so a mistake has to be made twice to go unnoticed.
"""

import json
from collections import Counter, defaultdict
from random import Random

import pytest
from helpers import CUTOFF, debt, opening
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from contract import Mode, Obligation, Proposal, Reason, Receipt
from gaia.audit import audit
from gaia.journal import dumps, fingerprint, loads, rebuild
from gaia.ledger import Ledger

SEQUENCES = 10_000
SHARDS = 10


class Model:
    def __init__(self, reserves: list[int]) -> None:
        self.reserves = reserves
        self.terms: dict[str, Obligation] = {}
        self.status: dict[str, str] = {}
        self.version = 1
        self.closed = False

    def recognize(self, o: Obligation) -> Reason | None:
        n = len(self.reserves)
        if self.closed:
            return Reason.CLOSED
        if o.amount <= 0 or o.sender == o.receiver or not (o.sender < n and o.receiver < n):
            return Reason.INVALID
        if o.payment_id in self.terms:
            return Reason.DUPLICATE
        self.terms[o.payment_id] = o
        self.status[o.payment_id] = "recognized"
        self.version += 1
        return None

    def release(self, pid: str, issuer: int) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if pid not in self.terms:
            return Reason.UNKNOWN
        if self.terms[pid].sender != issuer:
            return Reason.UNAUTHORIZED
        if self.status[pid] != "recognized":
            return Reason.DUPLICATE
        self.status[pid] = "eligible"
        self.version += 1
        return None

    def commit(self, p: Proposal) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if p.snapshot_version != self.version:
            return Reason.STALE
        if p.policy_id != "test":
            return Reason.UNAUTHORIZED
        if not p.payment_ids:
            return Reason.EMPTY
        if max(Counter(p.payment_ids).values()) > 1:
            return Reason.DUPLICATE
        if not set(p.payment_ids) <= self.terms.keys():
            return Reason.UNKNOWN
        if {self.status[pid] for pid in p.payment_ids} != {"eligible"}:
            return Reason.WRONG_STATUS
        after = list(self.reserves)
        lowest = 0
        for pid in p.payment_ids:
            o = self.terms[pid]
            after[o.sender] -= o.amount
            after[o.receiver] += o.amount
            lowest = min(lowest, *after)
        if (lowest if p.mode is Mode.ORDERED else min(after)) < 0:
            return Reason.UNFUNDED
        self.reserves = after
        for pid in p.payment_ids:
            self.status[pid] = "final"
        self.version += 2
        return None

    def close(self) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        self.closed = True
        self.version += 1
        for pid, status in self.status.items():
            if status != "final":
                self.status[pid] = "residual"
        return None


def run_sequence(rng: Random, *, check: bool = True) -> tuple[str, Counter[str]]:
    n = rng.randint(2, 5)
    reserves = [rng.randint(0, 30) for _ in range(n)]
    ledger, model = Ledger(opening(*reserves), "test", CUTOFF), Model(list(reserves))
    tally: Counter[str] = Counter()
    used: list[Proposal] = []
    time = 0
    close_at = rng.randint(15, 45)

    for step in range(close_at + 4):
        time = CUTOFF if step >= close_at else min(CUTOFF, time + rng.randint(0, 20))
        before = (ledger.version, dict(ledger.state.balances), dict(ledger.state.status))
        ids = list(model.terms) or ["ghost"]
        eligible = [pid for pid, status in model.status.items() if status == "eligible"]
        roll = rng.random()
        receipt: Receipt
        if step == close_at:
            op, receipt, expected = "close", ledger.close(), model.close()
        elif roll < 0.35:
            pid = rng.choice(ids) if rng.random() < 0.1 else f"p{step}"
            amount = 0 if rng.random() < 0.05 else rng.randint(1, 25)
            o = debt(pid, rng.randrange(n), rng.randrange(n + (rng.random() < 0.1)), amount, time)
            op, receipt, expected = "recognize", ledger.recognize(o), model.recognize(o)
        elif roll < 0.65:
            fresh = [pid for pid, status in model.status.items() if status == "recognized"]
            pid = rng.choice(fresh) if fresh and rng.random() < 0.8 else rng.choice([*ids, "ghost"])
            honest = pid in model.terms and rng.random() < 0.9
            issuer = model.terms[pid].sender if honest else rng.randrange(n)
            op, receipt, expected = (
                "release",
                ledger.release(time, pid, issuer),
                model.release(pid, issuer),
            )
        else:
            batch = rng.sample(eligible, rng.randint(0, min(6, len(eligible))))
            if rng.random() < 0.1:
                batch.append(rng.choice([*ids, "ghost"]))
            proposal = Proposal(
                model.version - (rng.random() < 0.05),
                "intruder" if rng.random() < 0.05 else "test",
                tuple(batch),
                rng.choice([Mode.ORDERED, Mode.SIMULTANEOUS]),
            )
            if used and rng.random() < 0.1:
                proposal = rng.choice(used)
            op, receipt, expected = (
                f"commit {proposal.mode}",
                ledger.commit(time, proposal),
                model.commit(proposal),
            )
            if receipt.accepted:
                used.append(proposal)

        tally[f"{op}: {receipt.reason or 'accepted'}"] += 1
        if not check:
            continue
        assert receipt.reason == expected, f"step {step}: {op}"
        if not receipt.accepted:
            after = (ledger.version, dict(ledger.state.balances), dict(ledger.state.status))
            assert after == before, f"step {step}: rejected {op} changed state"
        assert ledger.version == receipt.version == model.version
        assert list(ledger.reserves()) == model.reserves
        assert ledger.state.status == model.status
        audit(ledger.state, n, sum(reserves))

    if check:
        text = dumps(ledger.journal)
        assert rebuild(loads(text)) == ledger.state
        assert balances_from_text(text) == {
            tuple(account): amount for account, amount in ledger.state.balances.items()
        }
    return fingerprint(ledger.journal), tally


def balances_from_text(text: str) -> dict[tuple[str, ...], int]:
    """Rebuild balances from the saved file alone, using none of GAIA's code."""
    totals: defaultdict[tuple[str, ...], int] = defaultdict(int)
    for row in text.splitlines():
        for account, amount in json.loads(row)["lines"]:
            totals[tuple(account)] += amount
    return dict(totals)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.randoms(use_true_random=False))
def test_random_sequences_keep_the_books(rng: Random) -> None:
    """A quick version for everyday runs. Hypothesis shrinks any failure to a short sequence."""
    run_sequence(rng)


@pytest.mark.gate
@pytest.mark.parametrize("shard", range(SHARDS))
def test_gate_1(shard: int) -> None:
    tally: Counter[str] = Counter()
    size = SEQUENCES // SHARDS
    for seed in range(shard * size, (shard + 1) * size):
        journal, counts = run_sequence(Random(seed))
        replay, _ = run_sequence(Random(seed), check=False)
        assert journal == replay, f"seed {seed} did not replay identically"
        tally += counts
    print(f"\nshard {shard}: {size} sequences, {sum(tally.values())} events, {dict(tally)}")
    # The run proves little unless every outcome actually occurred.
    seen = {key.split(": ")[1] for key in tally}
    assert seen == {"accepted", *Reason}
    for mode in Mode:
        assert tally[f"commit {mode}: accepted"] and tally[f"commit {mode}: unfunded"]
