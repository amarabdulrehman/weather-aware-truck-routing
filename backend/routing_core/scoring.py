"""Turn scored checkpoints into per-route risk miles and an average risk."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

from .models import RiskLevel, ScoredCheckpoint


@dataclass(frozen=True, slots=True)
class Stretch:
    start_mile: float
    end_mile: float
    level: RiskLevel

    @property
    def miles(self) -> float:
        return self.end_mile - self.start_mile


def stretches(checkpoints: Sequence[ScoredCheckpoint]) -> list[Stretch]:
    """Each stretch between consecutive checkpoints takes the WORSE of its two ends.

    Conservative: the driver has to pass through the worse point.
    """
    return [
        Stretch(
            a.checkpoint.mile,
            b.checkpoint.mile,
            max(a.classification.level, b.classification.level),
        )
        for a, b in itertools.pairwise(checkpoints)
    ]


def risk_miles(parts: Sequence[Stretch]) -> dict[RiskLevel, float]:
    """Miles at each level. Always has all five keys and sums to the route length."""
    totals = {level: 0.0 for level in RiskLevel}
    for s in parts:
        totals[s.level] += s.miles
    return totals


def average_risk(parts: Sequence[Stretch], checkpoints: Sequence[ScoredCheckpoint]) -> float:
    """Distance-weighted mean level on the 0–4 scale."""
    total = sum(s.miles for s in parts)
    if total <= 0:
        # Degenerate trip (origin == destination): use the worst checkpoint.
        return float(max((c.classification.level for c in checkpoints), default=0))
    return sum(int(s.level) * s.miles for s in parts) / total
