"""Comparisons between two policies on the same simulated days."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

RESAMPLES = 10_000
MATERIAL = 0.05  # a 5% change in mean delay
GUARDRAIL = 0.02  # 2 percentage points of delay for the worst banks


@dataclass(frozen=True, slots=True)
class Interval:
    estimate: float
    low: float
    high: float


def reduction(baseline: Sequence[float], policy: Sequence[float], level: float = 0.95) -> Interval:
    """Fractional cut in the mean, relative to the baseline. Positive is an improvement."""
    means = _resampled_means(baseline, policy)
    return _interval(1 - np.mean(policy) / np.mean(baseline), 1 - means[:, 1] / means[:, 0], level)


def difference(baseline: Sequence[float], policy: Sequence[float], level: float = 0.95) -> Interval:
    """Change in the mean, policy minus baseline."""
    means = _resampled_means(baseline, policy)
    return _interval(np.mean(policy) - np.mean(baseline), means[:, 1] - means[:, 0], level)


def share_closed(start: Sequence[float], rule: Sequence[float], goal: Sequence[float]) -> Interval:
    """How much of the distance from `start` to `goal` the rule covers, in means."""
    means = _resampled_means(start, rule, goal)
    s, r, g = means.T
    return _interval(
        (np.mean(start) - np.mean(rule)) / (np.mean(start) - np.mean(goal)), (s - r) / (s - g)
    )


def combined(
    of_means: Callable[[np.ndarray], np.ndarray], *columns: Sequence[float], level: float = 0.95
) -> Interval:
    """Anything worked out from the means of several columns. `of_means` takes one row for each
    set of means and gives one number for each.
    """
    estimate = of_means(np.array([[np.mean(c) for c in columns]]))
    return _interval(float(estimate[0]), of_means(_resampled_means(*columns)), level)


def conclusion(delay: Interval, tail: Interval) -> str:
    """The decision rule fixed in docs/SPEC.md before any result was seen."""
    if delay.low > MATERIAL:
        if tail.high <= GUARDRAIL:
            return "Material improvement"
        return "Delay improved materially, but the bank-tail guardrail failed"
    if delay.high < -MATERIAL:
        return "Material harm"
    if delay.low >= -MATERIAL and delay.high <= MATERIAL:
        return "No material difference"
    return "Inconclusive"


def _resampled_means(*policies: Sequence[float]) -> np.ndarray:
    """Means over whole days drawn with replacement, keeping each day's figures together."""
    pairs = np.column_stack(policies)
    rng = np.random.default_rng(0)
    picks = rng.integers(0, len(pairs), size=(RESAMPLES, len(pairs)))
    means: np.ndarray = pairs[picks].mean(axis=1)
    return means


def _interval(estimate: float, resampled: np.ndarray, level: float = 0.95) -> Interval:
    tail = round((1 - level) / 2, 12)
    low, high = np.quantile(resampled, (tail, 1 - tail))
    return Interval(float(estimate), float(low), float(high))
