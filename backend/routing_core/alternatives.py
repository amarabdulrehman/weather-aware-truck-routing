"""Deduplicate near-identical routes and pick via-points to generate more."""

from __future__ import annotations

from collections.abc import Sequence

from .geometry import overlap_fraction, perpendicular_via, resample
from .models import LatLon, Route
from .sampling import RouteLine

OVERLAP_THRESHOLD = 0.85  # routes sharing more than this share of geometry are duplicates
MATCH_RADIUS_MILES = 0.62  # ~1 km
_PROBE_STEP_MILES = 1.0
_DENSE_STEP_MILES = 0.2

# Signed via-point offsets as a share of straight-line trip distance, tried in order.
VIA_OFFSETS: tuple[tuple[float, ...], ...] = ((0.15, -0.15), (0.30, -0.30))


def _samples(route: Route, step: float) -> list[LatLon]:
    line = RouteLine.from_route(route)
    return resample(line.points, line.cum, step)


def shared_fraction(a: Route, b: Route) -> float:
    """Geometry both routes share, as the smaller of the two directional overlaps.

    Using the minimum means a short route that is a subset of a long detour is
    still treated as distinct (the detour is a genuinely different drive).
    """
    a_probe, b_probe = _samples(a, _PROBE_STEP_MILES), _samples(b, _PROBE_STEP_MILES)
    a_dense, b_dense = _samples(a, _DENSE_STEP_MILES), _samples(b, _DENSE_STEP_MILES)
    return min(
        overlap_fraction(a_probe, b_dense, MATCH_RADIUS_MILES),
        overlap_fraction(b_probe, a_dense, MATCH_RADIUS_MILES),
    )


def is_duplicate(a: Route, b: Route) -> bool:
    return shared_fraction(a, b) > OVERLAP_THRESHOLD


def add_distinct(kept: list[Route], candidates: Sequence[Route], limit: int = 3) -> list[Route]:
    """Append candidates that aren't duplicates of anything kept, up to `limit` routes."""
    out = list(kept)
    for c in candidates:
        if len(out) >= limit:
            break
        if len(c.geometry) >= 2 and not any(is_duplicate(c, k) for k in out):
            out.append(c)
    return out


def via_points(origin: LatLon, dest: LatLon, offsets: Sequence[float]) -> list[LatLon]:
    return [perpendicular_via(origin, dest, f) for f in offsets]
