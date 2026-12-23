"""Draws one day of trade between bank customers, and the opening balances that go with it.

Customers of one bank buy goods from customers of another. Each sale is invoiced and paid the
same day, so the seller's receivable and the buyer's payable start at the moment of sale, and the
payment instruction follows at once. Nothing here depends on how payments are later settled.
"""

import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass

import numpy as np

from contract import Obligation
from gaia.ledger import Opening
from gaia.scenario import Scenario

# Each source of randomness has its own stream, so changing how one is used leaves the rest alone.
STREAMS = ("arrivals", "counterparties", "amounts", "shocks")


@dataclass(frozen=True, slots=True)
class Day:
    index: int
    opening: Opening
    obligations: tuple[Obligation, ...]

    @property
    def fingerprint(self) -> str:
        """Identifies the exact inputs, so matched runs can prove they used the same day."""
        payload = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode()).hexdigest()


def draw_day(scenario: Scenario, index: int) -> Day:
    s = scenario
    arrivals, counterparties, amounts, shocks = (
        np.random.default_rng(np.random.SeedSequence(s.seed, spawn_key=(index, stream)))
        for stream in range(len(STREAMS))
    )
    sizes = np.arange(1, s.banks + 1, dtype=float) ** -s.size_exponent
    sending = sizes * np.exp(s.shock_log_sd * shocks.standard_normal(s.banks))

    count = int(arrivals.poisson(s.mean_payments))
    even = np.sort(arrivals.integers(0, s.day_seconds, size=count))
    # The half second keeps rounding from moving anyone when the skew is 1.
    times = np.floor(s.day_seconds * ((even + 0.5) / s.day_seconds) ** (1 / s.arrival_skew))
    # The -sd²/2 term keeps the mean payment at `mean_amount` whatever the spread.
    log_mean = math.log(s.mean_amount) - s.amount_log_sd**2 / 2
    values = np.exp(log_mean + s.amount_log_sd * amounts.standard_normal(count))
    picks = counterparties.random((count, 2))

    obligations = []
    for k in range(count):
        sender = _pick(sending, picks[k, 0])
        others = sizes.copy()
        others[sender] = 0.0
        time = int(times[k])
        obligations.append(
            Obligation(
                payment_id=f"d{index:05d}-p{k:06d}",
                sender=sender,
                receiver=_pick(others, picks[k, 1]),
                amount=max(1, round(float(values[k]))),
                recognized_at=time,
                release_at=time,
                due_at=s.day_seconds,
            )
        )
    return Day(index, _opening(s, sizes, obligations), tuple(obligations))


def _pick(weights: np.ndarray, u: float) -> int:
    """Choose an index with probability proportional to its weight, from a uniform draw."""
    cumulative = np.cumsum(weights)
    return int(np.searchsorted(cumulative, u * cumulative[-1], side="right"))


def _opening(s: Scenario, sizes: np.ndarray, obligations: Sequence[Obligation]) -> Opening:
    expected_value = s.mean_payments * s.mean_amount
    reserves = split(round(s.reserve_share * expected_value), (sizes**s.reserve_exponent).tolist())
    # Customer deposits cover the day's purchases, so they never block a payment. Policies cannot
    # see deposits, so this leaks nothing about future payments.
    deposits = split(round(expected_value), sizes.tolist())
    for o in obligations:
        deposits[o.sender] += o.amount
    equity = [round(s.equity_share * d) for d in deposits]
    return Opening(tuple(reserves), tuple(deposits), tuple(equity))


def split(total: int, weights: Sequence[float]) -> list[int]:
    """Divide an integer in proportion to weights, exactly (largest remainder, then index)."""
    scale = sum(weights)
    exact = [total * w / scale for w in weights]
    parts = [math.floor(x) for x in exact]
    by_remainder = sorted(range(len(parts)), key=lambda i: (parts[i] - exact[i], i))
    for i in by_remainder[: total - sum(parts)]:
        parts[i] += 1
    if sum(parts) != total:
        raise ValueError("total is too large to split exactly")
    return parts
