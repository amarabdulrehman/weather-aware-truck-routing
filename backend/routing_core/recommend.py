"""Rank routes and explain the choice.

Ranking tuple, all ascending:
    (No-Travel miles, Severe miles, High miles, average risk, travel time)

No-Travel miles is not in the spec's list but goes first: a route through
No-Travel conditions can never be the safest. Mile comparisons use a
tolerance so rounding noise can't flip the order; within tolerance we fall
through to the next key.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cmp_to_key

from .models import RouteScore

MILES_TOLERANCE = 0.5
AVG_RISK_TOLERANCE = 0.005  # averages are shown to 2 decimals


@dataclass(frozen=True, slots=True)
class _Key:
    name: str
    get: Callable[[RouteScore], float]
    tol: float


KEYS: tuple[_Key, ...] = (
    _Key("no_travel_miles", lambda r: r.no_travel_miles, MILES_TOLERANCE),
    _Key("severe_miles", lambda r: r.severe_miles, MILES_TOLERANCE),
    _Key("high_miles", lambda r: r.high_miles, MILES_TOLERANCE),
    _Key("average_risk", lambda r: r.average_risk, AVG_RISK_TOLERANCE),
    _Key("duration_s", lambda r: r.duration_s, 0.0),
)


@dataclass(frozen=True, slots=True)
class Recommendation:
    ranking: list[RouteScore]
    deciding_key: str | None
    explanation: str
    all_no_travel: bool

    @property
    def best(self) -> RouteScore:
        return self.ranking[0]


def _deciding_key(a: RouteScore, b: RouteScore) -> tuple[str | None, int]:
    for key in KEYS:
        diff = key.get(a) - key.get(b)
        if abs(diff) > key.tol:
            return key.name, (-1 if diff < 0 else 1)
    return None, 0


def compare(a: RouteScore, b: RouteScore) -> int:
    return _deciding_key(a, b)[1]


def rank(scores: Sequence[RouteScore]) -> list[RouteScore]:
    """Stable sort by the ranking tuple (ties keep provider order)."""
    return sorted(scores, key=cmp_to_key(compare))


def _fmt_duration(seconds: float) -> str:
    minutes = round(abs(seconds) / 60)
    if minutes < 60:
        return f"{minutes} min"
    h, m = divmod(minutes, 60)
    return f"{h} h {m} min" if m else f"{h} h"


def _fmt_miles(m: float) -> str:
    return f"{m:.0f}"


def _time_clause(best: RouteScore, other: RouteScore) -> str:
    diff = best.duration_s - other.duration_s
    if abs(diff) < 60:
        return "about the same drive time"
    if diff > 0:
        return f"only {_fmt_duration(diff)} longer"
    return f"{_fmt_duration(diff)} faster"


def explain(best: RouteScore, runner_up: RouteScore | None, key: str | None) -> str:
    if runner_up is None:
        return f"Route {best.label} is the only route available for this trip."
    head = f"Route {best.label} recommended"
    other = f"Route {runner_up.label}"
    if key == "no_travel_miles":
        body = (
            f"{_fmt_miles(best.no_travel_miles)} No-Travel miles "
            f"({other}: {_fmt_miles(runner_up.no_travel_miles)})"
        )
    elif key == "severe_miles":
        body = (
            f"{_fmt_miles(best.severe_miles)} Severe miles "
            f"({other}: {_fmt_miles(runner_up.severe_miles)})"
        )
    elif key == "high_miles":
        body = (
            f"equal Severe miles, but {_fmt_miles(best.high_miles)} High miles "
            f"({other}: {_fmt_miles(runner_up.high_miles)})"
        )
    elif key == "average_risk":
        body = (
            f"equal Severe and High miles, but lower average risk "
            f"{best.average_risk:.2f} ({other}: {runner_up.average_risk:.2f})"
        )
    elif key == "duration_s":
        return (
            f"{head}: weather risk is equivalent to {other}, and it is "
            f"{_fmt_duration(runner_up.duration_s - best.duration_s)} faster."
        )
    else:
        return f"{head}: it is equivalent to {other} on risk and travel time."
    return f"{head}: {body}, and {_time_clause(best, runner_up)}."


def recommend(scores: Sequence[RouteScore]) -> Recommendation:
    if not scores:
        raise ValueError("no routes to recommend")
    ranking = rank(scores)
    best = ranking[0]
    runner_up = ranking[1] if len(ranking) > 1 else None
    key = _deciding_key(best, runner_up)[0] if runner_up else None
    all_nt = all(s.no_travel_miles > 0 for s in ranking)
    text = explain(best, runner_up, key)
    if all_nt:
        text = (
            f"Not recommended to depart at this time: every route crosses No-Travel conditions. "
            f"Least-bad option: {text}"
        )
    return Recommendation(ranking=ranking, deciding_key=key, explanation=text, all_no_travel=all_nt)
