"""Runs one day in a fixed order, so the same inputs always produce the same journal.

At any instant: recognitions, then releases, then the decision and its commit, then cutoff. If banks
may borrow, they do so after the decision, and the policy then decides once more.
Payment ID breaks remaining ties.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import IntEnum

from contract import Obligation, Policy, Proposal, Reason, Receipt
from gaia.audit import audit
from gaia.credit import Credit, repay_and_borrow
from gaia.ledger import Ledger, Opening


class Step(IntEnum):
    RECOGNIZE = 0
    RELEASE = 1
    DECIDE = 2
    CUTOFF = 3


@dataclass(frozen=True, slots=True)
class Decision:
    """`receipt` is None when the policy chose to settle nothing."""

    time: int
    proposal: Proposal
    receipt: Receipt | None


@dataclass(frozen=True, slots=True)
class Refusal:
    """An obligation or instruction the ledger turned away."""

    time: int
    step: Step
    payment_id: str
    reason: Reason


@dataclass(frozen=True, slots=True)
class DayRun:
    ledger: Ledger
    decisions: tuple[Decision, ...]
    refusals: tuple[Refusal, ...]


def run_day(
    opening: Opening,
    obligations: Sequence[Obligation],
    decision_times: Sequence[int],
    cutoff: int,
    policy: Policy,
    *,
    credit: Credit | None = None,
    audit_every_step: bool = True,
) -> DayRun:
    """With `audit_every_step` off, the books are still audited once at the end."""
    limits, collateral = (credit.limits, credit.collateral) if credit else (None, None)
    ledger = Ledger(opening, policy.policy_id, cutoff, limits, collateral)
    decisions: list[Decision] = []
    refusals: list[Refusal] = []

    def decide(time: int) -> None:
        proposal = policy.propose(ledger.snapshot(time))
        outcome = ledger.commit(time, proposal) if proposal.payment_ids else None
        decisions.append(Decision(time, proposal, outcome))

    for time, step, _, obligation in _schedule(obligations, decision_times, cutoff):
        if obligation is not None:
            if step is Step.RECOGNIZE:
                receipt = ledger.recognize(obligation)
            else:
                receipt = ledger.release(time, obligation.payment_id, obligation.sender)
            if receipt.reason is not None:
                refusals.append(Refusal(time, step, obligation.payment_id, receipt.reason))
        elif step is Step.DECIDE:
            decide(time)
            if credit and repay_and_borrow(ledger, time, credit):
                decide(time)
        else:
            ledger.close()
        if audit_every_step:
            audit(ledger.state, ledger.banks, ledger.total_reserves, collateral)
    audit(ledger.state, ledger.banks, ledger.total_reserves, collateral)
    return DayRun(ledger, tuple(decisions), tuple(refusals))


def rtgs_times(obligations: Sequence[Obligation], cutoff: int) -> tuple[int, ...]:
    """Decide after every release, for continuous settlement.

    Nothing else can unblock a queue: once a policy has done all it can, balances stay put until
    another payment is released.
    """
    return tuple(sorted({o.release_at for o in obligations if o.release_at <= cutoff} | {cutoff}))


def _schedule(
    obligations: Sequence[Obligation], decision_times: Sequence[int], cutoff: int
) -> Iterator[tuple[int, Step, str, Obligation | None]]:
    if any(t < 0 or t > cutoff for t in decision_times):
        raise ValueError("decision times must fall between opening and cutoff")
    events: list[tuple[int, Step, str, Obligation | None]] = [(cutoff, Step.CUTOFF, "", None)]
    events += [(t, Step.DECIDE, "", None) for t in decision_times]
    for o in obligations:
        events.append((o.recognized_at, Step.RECOGNIZE, o.payment_id, o))
        events.append((o.release_at, Step.RELEASE, o.payment_id, o))
    return iter(sorted(events, key=lambda e: e[:3]))
