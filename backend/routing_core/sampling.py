"""Place checkpoints along a route and estimate when the truck reaches each one."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from .geometry import METERS_PER_MILE, cumulative_miles, point_at_mile
from .models import Checkpoint, LatLon, Route

EtaMethod = Literal["provider_progress", "proportional"]
_EPS = 1e-6


@dataclass(frozen=True, slots=True)
class RouteLine:
    """A route polyline with cumulative mileposts.

    Haversine distances are scaled so the final milepost equals the provider's
    reported route length. This keeps checkpoint spacing, risk miles and the
    displayed distance consistent with each other.
    """

    points: list[LatLon]
    cum: list[float]

    @property
    def total_miles(self) -> float:
        return self.cum[-1] if self.cum else 0.0

    @classmethod
    def from_route(cls, route: Route) -> RouteLine:
        cum = cumulative_miles(route.geometry)
        provider_miles = route.distance_m / METERS_PER_MILE
        if cum[-1] > 0 and provider_miles > 0:
            k = provider_miles / cum[-1]
            cum = [c * k for c in cum]
        return cls(points=list(route.geometry), cum=cum)


def checkpoint_miles(total_miles: float, interval_miles: float) -> list[float]:
    """Mileposts 0, N, 2N, … plus the final mile. Origin and destination always included."""
    if interval_miles <= 0:
        raise ValueError("interval_miles must be positive")
    miles = [0.0]
    k = 1
    while k * interval_miles < total_miles - _EPS:
        miles.append(float(k * interval_miles))
        k += 1
    if total_miles > _EPS:
        miles.append(total_miles)
    return miles


def _progress_curve(route: Route, line: RouteLine) -> tuple[list[float], list[float]] | None:
    """(miles, seconds) knots from provider progress data, or None if unusable."""
    knots: list[tuple[float, float]] = []
    for p in sorted(route.progress, key=lambda p: p.point_index):
        if 0 <= p.point_index < len(line.cum):
            mile = line.cum[p.point_index]
            if knots and mile <= knots[-1][0]:
                continue
            knots.append((mile, p.travel_time_s))
    if len(knots) < 2:
        return None
    return [k[0] for k in knots], [k[1] for k in knots]


def eta_seconds(route: Route, line: RouteLine) -> tuple[list[float], EtaMethod]:
    """Travel seconds from departure to every vertex of the line.

    Prefers provider per-point travel times (TomTom `progress`), interpolating
    linearly by distance between known points. Falls back to proportional:
    `total_time × cum_miles / total_miles`.
    """
    curve = _progress_curve(route, line)
    total = line.total_miles
    if curve is None:
        if total <= 0:
            return [0.0] * len(line.cum), "proportional"
        return [route.duration_s * c / total for c in line.cum], "proportional"
    xs, ys = curve
    return [_interp(xs, ys, c) for c in line.cum], "provider_progress"


def _interp(xs: list[float], ys: list[float], x: float) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x) - 1
    t = (x - xs[i]) / (xs[i + 1] - xs[i])
    return ys[i] + (ys[i + 1] - ys[i]) * t


def place_checkpoints(
    route: Route, line: RouteLine, interval_miles: float
) -> tuple[list[Checkpoint], EtaMethod]:
    """Checkpoints every `interval_miles`, interpolated along the polyline, each with an ETA."""
    vertex_secs, method = eta_seconds(route, line)
    out: list[Checkpoint] = []
    for mile in checkpoint_miles(line.total_miles, interval_miles):
        secs = _interp(line.cum, vertex_secs, mile) if len(line.cum) > 1 else 0.0
        out.append(
            Checkpoint(
                mile=mile,
                point=point_at_mile(line.points, line.cum, mile),
                eta=route.depart_at + timedelta(seconds=secs),
            )
        )
    return out, method
