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
from gaia.collateral import Collateral
from gaia.journal import dumps, fingerprint, loads, rebuild
from gaia.ledger import Ledger, Loan

SEQUENCES = 10_000
SHARDS = 10


class Model:
    def __init__(
        self,
        reserves: list[int],
        limits: list[int] | None = None,
        collateral: Collateral | None = None,
    ) -> None:
        n = len(reserves)
        self.collateral = collateral
        self.free = [b - p for b, p in zip(collateral.bonds, collateral.pledged, strict=True)] if (
            collateral) else [0] * n  # fmt: skip
        self.pledged = list(collateral.pledged) if collateral else [0] * n
        self.moving: list[tuple[int, int, int, str]] = []  # bank, amount, due, where to
        self.limits = limits or [0] * len(reserves)
        self.owed: Counter[tuple[int, int | None]] = Counter()  # by borrower and lender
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

    def borrow(self, pid: str, issuer: int, loans: tuple[Loan, ...]) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if pid not in self.terms:
            return Reason.UNKNOWN
        o = self.terms[pid]
        if o.sender != issuer:
            return Reason.UNAUTHORIZED
        if self.status[pid] != "eligible":
            return Reason.WRONG_STATUS
        if not loans:
            return Reason.EMPTY
        given = {x.lender: x.amount for x in loans}
        if len(given) < len(loans):
            return Reason.DUPLICATE
        if min(given.values()) < 1 or not given.keys() <= {None, *range(len(self.reserves))} - {
            issuer
        }:
            return Reason.INVALID
        total = sum(given.values())
        if total + sum(v for (b, _), v in self.owed.items() if b == issuer) > self.limits[issuer]:
            return Reason.OVER_LIMIT
        central = given.get(None, 0)
        if self.collateral and central and not self.enough(issuer, self.pledged[issuer], central):
            return Reason.UNBACKED
        after = list(self.reserves)
        for lender, amount in given.items():
            if lender is not None:
                after[lender] -= amount
        after[issuer] += total - o.amount
        if min(after) < 0:
            return Reason.UNFUNDED
        after[o.receiver] += o.amount
        self.reserves = after
        self.owed.update({(issuer, lender): amount for lender, amount in given.items()})
        self.status[pid] = "final"
        self.version += 3
        return None

    def enough(self, b: int, pledged: int, more: int = 0) -> bool:
        """Whether these bonds, less the haircut, cover what the bank owes the central bank."""
        assert self.collateral
        return (self.owed[b, None] + more) * 100 <= pledged * (100 - self.collateral.haircut / 100)

    def move(self, b: int, amount: int, time: int, where: str) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if amount < 1 or b >= len(self.reserves):
            return Reason.INVALID
        source = self.free if where == "out" else self.pledged
        if source[b] < amount:
            return Reason.UNFUNDED
        if where == "back" and not self.enough(b, self.pledged[b] - amount):
            return Reason.UNBACKED
        assert self.collateral
        source[b] -= amount
        self.moving.append((b, amount, time + self.collateral.wait, where))
        self.version += 1
        return None

    def deliver(self, time: int) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        for m in list(self.moving):
            b, amount, due, where = m
            if due <= time:
                (self.pledged if where == "out" else self.free)[b] += amount
                self.moving.remove(m)
                self.version += 1
        return None

    def on_the_way(self, b: int, where: str) -> int:
        return sum(m[1] for m in self.moving if m[0] == b and m[3] == where)

    def repay(self, borrower: int, loan: Loan) -> Reason | None:
        if self.closed:
            return Reason.CLOSED
        if not 1 <= loan.amount <= self.owed[borrower, loan.lender]:
            return Reason.INVALID
        if loan.amount > self.reserves[borrower]:
            return Reason.UNFUNDED
        self.owed[borrower, loan.lender] -= loan.amount
        self.reserves[borrower] -= loan.amount
        if loan.lender is not None:
            self.reserves[loan.lender] += loan.amount
        self.version += 1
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


def random_loans(rng: Random, o: Obligation | None, model: Model) -> tuple[Loan, ...]:
    """Usually just enough for the payment, from lenders who can usually afford it."""
    n = len(model.reserves)
    lenders: list[int | None] = [None, *range(n + (rng.random() < 0.05))]
    if o is not None and rng.random() < 0.9:
        lenders.remove(o.sender)
    chosen = rng.sample(lenders, min(rng.choice([0, 1, 1, 1, 2, 2]), len(lenders)))
    left = max(1, o.amount - model.reserves[o.sender]) if o else 5
    loans = []
    for k, lender in enumerate(chosen):
        amount = left if k == len(chosen) - 1 else rng.randint(0, left)
        loans.append(Loan(lender, amount - (rng.random() < 0.05)))
        left -= amount
    if loans and rng.random() < 0.05:
        loans.append(loans[0])
    return tuple(loans)


def run_sequence(
    rng: Random, *, check: bool = True, credit: bool = False, bonds: bool = False
) -> tuple[str, Counter[str]]:
    n = rng.randint(2, 5)
    reserves = [rng.randint(0, 30) for _ in range(n)]
    limits = [rng.randint(0, 30) for _ in range(n)] if credit else None
    collateral = None
    if bonds:
        owned = [rng.randint(0, 40) for _ in range(n)]
        pledged = [rng.randint(0, b) for b in owned]
        collateral = Collateral(tuple(owned), tuple(pledged), rng.choice([0, 100, 1500, 5000]),
                                rng.randint(0, 60))  # fmt: skip
    ledger = Ledger(
        opening(*reserves), "test", CUTOFF, tuple(limits) if limits else None, collateral
    )
    model = Model(list(reserves), limits, collateral)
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
        elif bonds and rng.random() < 0.3:
            b = rng.randrange(n + (rng.random() < 0.05))
            where = rng.choice(["out", "back", "arrive"])
            most = (model.free if where == "out" else model.pledged)[b] if b < n else 5
            amount = rng.randint(0, most + (rng.random() < 0.1))
            if where == "arrive":
                op, receipt, expected = "deliver", ledger.deliver(time), model.deliver(time)
            else:
                op = "pledge" if where == "out" else "take back"
                ask = ledger.pledge if where == "out" else ledger.take_back
                receipt, expected = ask(time, b, amount), model.move(b, amount, time, where)
        elif credit and rng.random() < 0.3:
            waiting = [pid for pid in eligible if model.terms[pid].amount > 0]
            pid = rng.choice(waiting) if waiting and rng.random() < 0.9 else rng.choice(ids)
            due = model.terms.get(pid)
            issuer = due.sender if due and rng.random() < 0.95 else rng.randrange(n)
            loans = random_loans(rng, due, model)
            op = "borrow"
            receipt = ledger.pay_on_credit(time, pid, issuer, loans)
            expected = model.borrow(pid, issuer, loans)
        elif credit and rng.random() < 0.25:
            debts = [key for key, amount in model.owed.items() if amount]
            key = rng.choice(debts) if debts and rng.random() < 0.9 else (rng.randrange(n), None)
            loan = Loan(key[1], rng.randint(0, model.owed[key] + (rng.random() < 0.1)))
            op, receipt, expected = (
                "repay",
                ledger.repay(time, key[0], loan),
                model.repay(key[0], loan),
            )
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
        for b in range(n):
            owed = {loan.lender: loan.amount for loan in ledger.debts(b)}
            assert owed == {k: v for (who, k), v in model.owed.items() if who == b and v}
            held = ledger.bonds(b)
            assert (held.free, held.pledged) == (model.free[b], model.pledged[b])
            assert (held.sent, held.returning) == (
                model.on_the_way(b, "out"),
                model.on_the_way(b, "back"),
            )
        audit(ledger.state, n, sum(reserves), collateral)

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
    run_sequence(rng, credit=True)
    run_sequence(rng, credit=True, bonds=True)


@pytest.mark.gate
@pytest.mark.parametrize("extra", ["none", "credit", "bonds"])
@pytest.mark.parametrize("shard", range(SHARDS))
def test_gate_1(shard: int, extra: str) -> None:
    credit, bonds = extra != "none", extra == "bonds"
    tally: Counter[str] = Counter()
    size = SEQUENCES // SHARDS
    for seed in range(shard * size, (shard + 1) * size):
        journal, counts = run_sequence(Random(seed), credit=credit, bonds=bonds)
        replay, _ = run_sequence(Random(seed), check=False, credit=credit, bonds=bonds)
        assert journal == replay, f"seed {seed} did not replay identically"
        tally += counts
    print(f"\nshard {shard}: {size} sequences, {sum(tally.values())} events, {dict(tally)}")
    # The run proves little unless every outcome actually occurred.
    seen = {key.split(": ")[1] for key in tally}
    # Nobody tries to borrow without credit, and nothing needs backing without bonds. Banks do not
    # fail in this ledger, only in the one for bond trades.
    never = {Reason.FAILED} | ({Reason.OVER_LIMIT} if not credit else set())
    never |= {Reason.UNBACKED} if not bonds else set()
    assert seen == {"accepted", *Reason} - never
    if credit:
        assert {k for k in tally if k.startswith("borrow")} == {
            f"borrow: {x}" for x in ("accepted", *Reason) if x not in {Reason.STALE, *never}
        }
        assert tally["borrow: accepted"] > (200 if bonds else 500)
        assert tally["repay: accepted"] and tally["repay: unfunded"] and tally["repay: invalid"]
    if bonds:
        moved = {"accepted", Reason.CLOSED, Reason.INVALID, Reason.UNFUNDED}
        assert {k for k in tally if k.startswith("pledge")} == {f"pledge: {x}" for x in moved}
        assert {k for k in tally if k.startswith("take back")} == {
            f"take back: {x}" for x in (*moved, Reason.UNBACKED)
        }
    for mode in Mode:
        assert tally[f"commit {mode}: accepted"] and tally[f"commit {mode}: unfunded"]
