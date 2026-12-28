"""Bonds that banks pledge to the central bank to back what they borrow from it within the day."""

from dataclasses import dataclass

WHOLE = 10_000  # basis points


@dataclass(frozen=True, slots=True)
class Collateral:
    """Amounts are market values in minor units, by bank."""

    bonds: tuple[int, ...]  # everything the bank owns, wherever it is
    pledged: tuple[int, ...]  # the part already pledged at the opening
    haircut: int  # in basis points. Bonds back their value less this
    wait: int  # seconds for bonds to move, either way
    keep: bool = True  # pledges stay until the close, and are not taken back when no longer needed

    def __post_init__(self) -> None:
        if len(self.bonds) != len(self.pledged) or not all(
            0 <= p <= b for p, b in zip(self.pledged, self.bonds, strict=True)
        ):
            raise ValueError("a bank cannot pledge more bonds than it has")
        if not 0 <= self.haircut < WHOLE or self.wait < 0:
            raise ValueError("a haircut must be below 100% and a wait cannot be negative")

    def backs(self, bonds: int) -> int:
        """The most that can be lent against these bonds."""
        return bonds * (WHOLE - self.haircut) // WHOLE

    def needed(self, loan: int) -> int:
        """The fewest bonds that back this loan."""
        return -(-loan * WHOLE // (WHOLE - self.haircut))
