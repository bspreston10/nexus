"""When banks borrow and repay, if they are allowed to. The ledger enforces the limits.

After each decision, a bank with a loan repays what its queue does not need. Then banks short of
money for a queued payment borrow the shortfall and pay it, smallest payments first.

If loans need collateral, a bank asks for just enough bonds to back what it wants to borrow, and can
borrow once they have arrived.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from contract import Receipt
from gaia.collateral import Collateral
from gaia.ledger import Ledger, Loan


@dataclass(frozen=True, slots=True)
class Credit:
    limits: tuple[int, ...]  # the most each bank may owe at once
    last_loan: int  # from this time on nobody borrows, and all spare money goes to repayment
    between_banks: bool = False  # banks with idle money lend, instead of the central bank
    collateral: Collateral | None = None  # what backs loans from the central bank

    def __post_init__(self) -> None:
        if self.between_banks and self.collateral:
            raise ValueError("only loans from the central bank are backed by collateral")


def repay_and_borrow(ledger: Ledger, time: int, credit: Credit) -> bool:
    """True if any payment was settled with borrowed money."""
    if credit.collateral:
        _accepted(ledger.deliver(time))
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
    borrowed, kept, waiting = False, [0] * ledger.banks, [0] * ledger.banks
    if ending:
        _return_bonds(ledger, time, credit, waiting)
        return False
    for p in sorted(queue, key=lambda p: (p.amount, p.payment_id)):
        reserves = ledger.reserves()
        short = p.amount - (reserves[p.sender] - kept[p.sender])
        if short <= 0:
            kept[p.sender] += p.amount  # no loan needed, so the policy can pay it afterwards
            continue
        owes = sum(loan.amount for loan in ledger.debts(p.sender)) + waiting[p.sender] + short
        if owes > credit.limits[p.sender]:
            continue
        if credit.collateral and owes > ledger.backed(p.sender):
            _call_bonds(ledger, time, credit, p.sender, owes)
            if owes > ledger.backed(p.sender):
                waiting[p.sender] += short  # to be borrowed once the bonds are there
                kept[p.sender] = reserves[p.sender]
                continue
        loans: tuple[Loan, ...] = (Loan(None, short),)
        if credit.between_banks:
            loans = lenders(p.sender, short, reserves, needed)
        if loans:
            _accepted(ledger.pay_on_credit(time, p.payment_id, p.sender, loans))
            needed[p.sender] -= p.amount
            borrowed = True
    _return_bonds(ledger, time, credit, waiting)
    return borrowed


def _call_bonds(ledger: Ledger, time: int, credit: Credit, b: int, owes: int) -> None:
    """Send enough bonds to back what the bank would owe, unless they would arrive too late."""
    c = credit.collateral
    if c is None or time + c.wait >= credit.last_loan:
        return
    held = ledger.bonds(b)
    amount = min(held.free, c.needed(owes) - held.pledged - held.sent)
    if amount > 0:
        _accepted(ledger.pledge(time, b, amount))
        _accepted(ledger.deliver(time))  # at once, if there is no wait


def _return_bonds(ledger: Ledger, time: int, credit: Credit, waiting: Sequence[int]) -> None:
    """Take back pledges not needed for loans, made or waiting, but never those of the opening."""
    c = credit.collateral
    if c is None or c.keep:
        return
    for b in range(ledger.banks):
        held, owes = ledger.bonds(b), sum(loan.amount for loan in ledger.debts(b))
        wanted = c.needed(owes + waiting[b])
        least = max(c.pledged[b], c.needed(owes))
        amount = min(held.pledged - least, held.pledged + held.sent - wanted)
        if amount > 0:
            _accepted(ledger.take_back(time, b, amount))
    _accepted(ledger.deliver(time))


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
