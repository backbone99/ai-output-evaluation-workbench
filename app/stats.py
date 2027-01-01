"""Statistics for evaluation results.

Pure functions over plain Python data — no database, no I/O — so every
formula can be verified against hand-computed values in the test suite.

Terminology:
- A *score* is an integer rubric rating from 1 to 5.
- A *preference* is a pairwise judgement: ``"A"``, ``"B"`` or ``"tie"``.
- *Agreement* compares two evaluators who judged the same items.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Iterable, Optional, Sequence

SCORE_MIN = 1
SCORE_MAX = 5


def mean(values: Sequence[float]) -> Optional[float]:
    """Arithmetic mean, or ``None`` for an empty sequence."""
    if not values:
        return None
    return sum(values) / len(values)


def median(values: Sequence[float]) -> Optional[float]:
    """Median (average of the two middle values for even counts)."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def stdev(values: Sequence[float]) -> Optional[float]:
    """Population standard deviation, or ``None`` when undefined (<2 values
    still returns 0.0 for a single value, which is the population stdev)."""
    if not values:
        return None
    avg = sum(values) / len(values)
    variance = sum((value - avg) ** 2 for value in values) / len(values)
    return math.sqrt(variance)


def score_distribution(values: Iterable[int]) -> dict[str, int]:
    """Count of each score 1..5, always including zero-count buckets."""
    counts = Counter(values)
    return {str(score): counts.get(score, 0) for score in range(SCORE_MIN, SCORE_MAX + 1)}


def summarise_scores(values: Sequence[int]) -> dict:
    """Full summary block for one criterion's scores."""
    return {
        "count": len(values),
        "mean": _round(mean(values)),
        "median": _round(median(values)),
        "stdev": _round(stdev(values)),
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "distribution": score_distribution(values),
    }


def pairwise_summary(preferences: Iterable[Optional[str]]) -> dict:
    """Win/tie counts and rates for pairwise A/B preferences.

    ``win_rate_a`` / ``win_rate_b`` are shares of all decided comparisons
    (ties included in the denominator), which is the convention most
    evaluation reports use; ``decisive_win_rate_a`` excludes ties for
    readers who prefer that view.
    """
    counts = Counter(p for p in preferences if p in ("A", "B", "tie"))
    total = counts["A"] + counts["B"] + counts["tie"]
    decisive = counts["A"] + counts["B"]

    def rate(numerator: int, denominator: int) -> Optional[float]:
        if denominator == 0:
            return None
        return round(numerator / denominator, 4)

    return {
        "total": total,
        "wins_a": counts["A"],
        "wins_b": counts["B"],
        "ties": counts["tie"],
        "win_rate_a": rate(counts["A"], total),
        "win_rate_b": rate(counts["B"], total),
        "tie_rate": rate(counts["tie"], total),
        "decisive_win_rate_a": rate(counts["A"], decisive),
        "decisive_win_rate_b": rate(counts["B"], decisive),
    }


def percent_agreement(pairs: Sequence[tuple]) -> Optional[float]:
    """Share of pairs where both raters gave exactly the same label."""
    if not pairs:
        return None
    agreed = sum(1 for left, right in pairs if left == right)
    return round(agreed / len(pairs), 4)


def cohens_kappa(pairs: Sequence[tuple]) -> Optional[float]:
    """Cohen's kappa for two raters over paired categorical labels.

    Returns ``None`` when there are no pairs.  Edge cases:

    - Perfect agreement with varied labels -> 1.0.
    - Both raters use a single identical label for everything: expected
      agreement is 1.0, so kappa is mathematically undefined (0/0).  By
      convention here that returns 1.0, because the raters did agree on
      every item; callers should read it together with percent agreement.
    - Agreement exactly at chance level -> 0.0; worse than chance -> negative.
    """
    if not pairs:
        return None
    total = len(pairs)
    observed = sum(1 for left, right in pairs if left == right) / total

    left_counts = Counter(left for left, _ in pairs)
    right_counts = Counter(right for _, right in pairs)
    labels = set(left_counts) | set(right_counts)
    expected = sum(
        (left_counts[label] / total) * (right_counts[label] / total)
        for label in labels
    )
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return round((observed - expected) / (1.0 - expected), 4)


def agreement_summary(pairs: Sequence[tuple]) -> dict:
    """Percent agreement + kappa + pair count in one block."""
    return {
        "pairs": len(pairs),
        "percent_agreement": percent_agreement(pairs),
        "cohens_kappa": cohens_kappa(pairs),
    }


def mean_absolute_difference(pairs: Sequence[tuple[float, float]]) -> Optional[float]:
    """Mean |a - b| for numeric score pairs; complements kappa for 1-5 scales,
    where being off by one point is less serious than being off by four."""
    if not pairs:
        return None
    return round(sum(abs(left - right) for left, right in pairs) / len(pairs), 4)


def completion_progress(total_items: int, evaluated_items: int) -> dict:
    """How much of a project has at least one evaluation."""
    percent = None
    if total_items > 0:
        percent = round(100.0 * evaluated_items / total_items, 1)
    return {
        "total_items": total_items,
        "evaluated_items": evaluated_items,
        "remaining_items": max(total_items - evaluated_items, 0),
        "percent_complete": percent,
    }


def _round(value: Optional[float], digits: int = 4) -> Optional[float]:
    if value is None:
        return None
    return round(value, digits)
