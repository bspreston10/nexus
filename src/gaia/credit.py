"""When banks borrow and repay, if they are allowed to. The ledger enforces the limits.

After each decision, a bank with a loan repays what its queue does not need. Then banks short of
money for a queued payment borrow the shortfall and pay it, smallest payments first.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from contract import Receipt
from gaia.ledger import Ledger, Loan


@dataclass(frozen=True, slots=True)
class Credit:
    limits: tuple[int, ...]  # the most each bank may owe at once
    last_loan: int  # from this time on nobody borrows, and all spare money goes to repayment
    between_banks: bool = False  # banks with idle money lend, instead of the central bank


def repay_and_borrow(ledger: Ledger, time: int, credit: Credit) -> bool:
    """True if any payment was settled with borrowed money."""
    queue = ledger.snapshot(time).queue
    needed = [0] * ledger.banks
    for p in queue:
        needed[p.sender] += p.amount
    ending = time >= credit.last_loan
    for b in range(ledger.banks):
        spare = ledger.reserves()[b] - (0 if ending else needed[b])
        for owed in ledger.debts(b):
            amount = min(owed.amount, spare)
            if amount > 0:
                _accepted(ledger.repay(time, b, Loan(owed.lender, amount)))
                spare -= amount
    if ending:
        return False
    borrowed, kept = False, [0] * ledger.banks
    for p in sorted(queue, key=lambda p: (p.amount, p.payment_id)):
        reserves = ledger.reserves()
        short = p.amount - (reserves[p.sender] - kept[p.sender])
        if short <= 0:
            kept[p.sender] += p.amount  # no loan needed, so the policy can pay it afterwards
            continue
        if sum(loan.amount for loan in ledger.debts(p.sender)) + short > credit.limits[p.sender]:
            continue
        loans: tuple[Loan, ...] = (Loan(None, short),)
        if credit.between_banks:
            loans = lenders(p.sender, short, reserves, needed)
        if loans:
            _accepted(ledger.pay_on_credit(time, p.payment_id, p.sender, loans))
            needed[p.sender] -= p.amount
            borrowed = True
    return borrowed


def lenders(
    borrower: int, amount: int, reserves: Sequence[int], needed: Sequence[int]
) -> tuple[Loan, ...]:
    """Banks with the most idle money lend first. Nothing if they cannot cover all of it."""
    idle = {b: r - n for b, (r, n) in enumerate(zip(reserves, needed, strict=True))}
    loans = []
    for b in sorted(idle, key=lambda b: (-idle[b], b)):
        given = min(amount, idle[b])
        if b != borrower and given > 0:
            loans.append(Loan(b, given))
            amount -= given
    return () if amount else tuple(loans)


def _accepted(receipt: Receipt) -> None:
    if not receipt.accepted:
        raise RuntimeError(f"the ledger refused a loan or repayment: {receipt.reason}")
