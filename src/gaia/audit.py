"""Independent check that the books agree with each other and with the payment records.

The ledger enforces balance record by record. This looks at the accumulated state instead, so it
also catches postings that balance but land in the wrong place.
"""

from collections import defaultdict
from collections.abc import Mapping

from gaia.collateral import Collateral
from gaia.journal import CENTRAL_BANK, Account, State, Status, bank, customer

ASSETS = frozenset(
    {
        "securities",
        "reserves",
        "loans",
        "interbank_receivable",
        "deposit",
        "goods",
        "trade_receivable",
        "payment_in_transit",
        "loans_to_banks",
        "interbank_lending",
        "bonds",
        "bonds_sent",
        "bonds_pledged",
        "bonds_returning",
    }
)

# (holder's account, counterparty's account): the two sides of one claim
BILATERAL = {
    "interbank_receivable": "interbank_payable",
    "trade_receivable": "trade_payable",
    "loans_to_banks": "central_bank_borrowing",
    "interbank_lending": "interbank_borrowing",
}


class AuditError(Exception):
    pass


def audit(
    state: State, banks: int, total_reserves: int, collateral: Collateral | None = None
) -> None:
    """Raise `AuditError` naming the first broken invariant.

    `total_reserves` is what banks held at the opening. Only central bank credit can add to it. With
    `collateral`, central bank loans must be backed and no bank may gain or lose bonds.
    """
    balances = state.balances
    _signs_and_totals(balances)
    _claims(balances, banks)
    reserves = [balances.get(Account(bank(i), "reserves"), 0) for i in range(banks)]
    created = sum(v for a, v in balances.items() if a.name == "loans_to_banks")
    if sum(reserves) != total_reserves + created:
        raise AuditError(
            f"bank reserves total {sum(reserves)}, expected {total_reserves + created}"
        )
    _subledger(state)
    if collateral:
        _bonds(balances, collateral)


def _signs_and_totals(balances: Mapping[Account, int]) -> None:
    totals: defaultdict[str, int] = defaultdict(int)
    for account, amount in balances.items():
        totals[account.entity] += amount
        if amount and (amount > 0) != (account.name in ASSETS):
            raise AuditError(f"{account} is on the wrong side: {amount}")
    for entity, total in totals.items():
        if total:
            raise AuditError(f"{entity} is out of balance by {total}")


def _claims(balances: Mapping[Account, int], banks: int) -> None:
    def get(entity: str, name: str, counterparty: str = "") -> int:
        return balances.get(Account(entity, name, counterparty), 0)

    def match(label: str, asset: int, liability: int) -> None:
        if asset + liability:
            raise AuditError(f"{label}: asset {asset} does not match liability {liability}")

    sums: defaultdict[tuple[str, str], int] = defaultdict(int)
    for (entity, name, counterparty), amount in balances.items():
        sums[entity, name] += amount
        if name in BILATERAL:
            match(f"{entity} {name}", amount, get(counterparty, BILATERAL[name], entity))
    for receivable, payable in BILATERAL.items():
        match(
            f"all {receivable}",
            sum(v for (_, name), v in sums.items() if name == receivable),
            sum(v for (_, name), v in sums.items() if name == payable),
        )
    for i in range(banks):
        b, c = bank(i), customer(i)
        match(f"{b} reserves", get(b, "reserves"), get(CENTRAL_BANK, "reserve_accounts", b))
        match(f"{c} deposit", get(c, "deposit"), get(b, "deposits"))
        match(f"{b} loans", get(b, "loans"), get(c, "loans_payable"))
        match(f"{c} in transit", get(c, "payment_in_transit"), sums[b, "interbank_payable"])
        match(f"{b} pending credit", sums[b, "interbank_receivable"], get(b, "pending_credit"))


def _bonds(balances: Mapping[Account, int], collateral: Collateral) -> None:
    for i, opening in enumerate(collateral.bonds):
        b = bank(i)
        owned = sum(v for a, v in balances.items() if a.entity == b and a.name.startswith("bonds"))
        if owned != opening:
            raise AuditError(f"{b} has bonds worth {owned}, expected {opening}")
        pledged = balances.get(Account(b, "bonds_pledged", CENTRAL_BANK), 0)
        owed = -balances.get(Account(b, "central_bank_borrowing", CENTRAL_BANK), 0)
        if owed * 10_000 > pledged * (10_000 - collateral.haircut):
            raise AuditError(f"{b} owes {owed}, backed by bonds worth only {pledged}")


def _subledger(state: State) -> None:
    """Amounts owed on the books equal the unpaid payments, pair by pair."""
    unpaid: defaultdict[Account, int] = defaultdict(int)
    for payment_id, status in state.status.items():
        if status in (Status.SETTLED, Status.FINAL):
            continue
        o = state.obligations[payment_id]
        unpaid[Account(customer(o.sender), "trade_payable", customer(o.receiver))] -= o.amount
        if payment_id in state.released_at:
            unpaid[Account(bank(o.sender), "interbank_payable", bank(o.receiver))] -= o.amount
    booked = {
        account: amount
        for account, amount in state.balances.items()
        if account.name in ("trade_payable", "interbank_payable")
    }
    for account in booked.keys() | unpaid.keys():
        on_books, owed = booked.get(account, 0), unpaid[account]
        if on_books != owed:
            raise AuditError(f"{account} is {on_books}, but unpaid items total {owed}")
