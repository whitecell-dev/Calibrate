"""Scoring: Brier score, Brier skill score, calibration buckets.

All functions are pure and read-only. Scores are never written as Convergence
authority claims; they are derived, disposable metrics.
"""

from __future__ import annotations


def brier(probability, outcome) -> float:
    """Brier score for a single probabilistic forecast: (p - o)^2."""
    p = float(probability)
    o = float(outcome)
    return (p - o) ** 2


def market_baseline(market_probability, outcome) -> float:
    """Brier score of the market consensus forecast for the same outcome."""
    return (float(market_probability) - float(outcome)) ** 2


def bss(probability, outcome, market_probability) -> float | None:
    """Brier skill score: 1 - BS_forecast / BS_market.

    Returns None when the market baseline Brier score is zero, because the
    comparison is undefined (division by zero). The underlying Brier scores are
    available separately via brier() and market_baseline().
    """
    base = market_baseline(market_probability, outcome)
    if base <= 0.0:
        return None
    return 1.0 - brier(probability, outcome) / base


def brier_mean(forecasts) -> float:
    """Mean Brier score over a list of (probability, outcome) pairs."""
    if not forecasts:
        return 0.0
    return sum(brier(p, o) for p, o in forecasts) / len(forecasts)


def calibration_buckets(forecasts, n_buckets: int = 10) -> list[dict]:
    """Bin forecasts into probability buckets.

    Returns one dict per nonempty bucket with: bucket index, probability range,
    mean forecast, mean outcome, count, and a sample label (n={count}).
    """
    if n_buckets < 1:
        raise ValueError("n_buckets must be positive")
    buckets = [[] for _ in range(n_buckets)]
    for probability, outcome in forecasts:
        p = float(probability)
        index = min(int(p * n_buckets), n_buckets - 1)
        buckets[index].append((p, float(outcome)))
    result = []
    for index, entries in enumerate(buckets):
        if not entries:
            continue
        count = len(entries)
        lo = index / n_buckets
        hi = (index + 1) / n_buckets
        mean_forecast = sum(p for p, _ in entries) / count
        mean_outcome = sum(o for _, o in entries) / count
        result.append(
            {
                "bucket": index,
                "range": [lo, hi],
                "mean_forecast": mean_forecast,
                "mean_outcome": mean_outcome,
                "count": count,
                "sample_label": f"n={count}",
            }
        )
    return result
