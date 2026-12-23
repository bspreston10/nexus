"""Scenario settings, read from TOML. Every value is explicit; there are no hidden defaults."""

import tomllib
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Scenario:
    name: str
    seed: int
    banks: int
    size_exponent: float  # bank size is proportional to 1 / rank ** size_exponent
    mean_payments: float  # expected payments per day
    mean_amount: int  # expected payment, minor units
    amount_log_sd: float
    shock_log_sd: float  # daily shock to each bank's share of sending
    arrival_skew: float  # 1 spreads payments evenly over the day; higher values make them later
    day_seconds: int
    decision_seconds: int
    reserve_share: float  # total opening reserves / expected daily value
    reserve_exponent: float  # each bank's reserves are proportional to size ** reserve_exponent
    equity_share: float  # bank equity / customer deposits

    def __post_init__(self) -> None:
        if self.banks < 2:
            raise ValueError("need at least two banks")
        for f in (
            "mean_payments",
            "mean_amount",
            "arrival_skew",
            "day_seconds",
            "decision_seconds",
        ):
            if getattr(self, f) <= 0:
                raise ValueError(f"{f} must be positive")
        for f in (
            "seed",
            "size_exponent",
            "amount_log_sd",
            "shock_log_sd",
            "reserve_share",
            "reserve_exponent",
            "equity_share",
        ):
            if getattr(self, f) < 0:
                raise ValueError(f"{f} must not be negative")

    @property
    def decision_times(self) -> tuple[int, ...]:
        """Every `decision_seconds`, and always at cutoff."""
        regular = range(self.decision_seconds, self.day_seconds, self.decision_seconds)
        return (*regular, self.day_seconds)


def load(path: Path) -> Scenario:
    raw = tomllib.loads(path.read_text())
    expected = {f.name for f in fields(Scenario)}
    if raw.keys() != expected:
        missing, unknown = sorted(expected - raw.keys()), sorted(raw.keys() - expected)
        raise ValueError(f"{path}: missing {missing}, unknown {unknown}")
    return Scenario(**raw)
