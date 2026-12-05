"""Spherical geometry helpers: distances, interpolation along a polyline, offsets."""

from __future__ import annotations

import itertools
import math
from bisect import bisect_right
from collections.abc import Sequence

from .models import LatLon

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344


def haversine_miles(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative_miles(points: Sequence[LatLon]) -> list[float]:
    """Cumulative haversine distance at each vertex; first element is 0."""
    cum = [0.0]
    for prev, cur in itertools.pairwise(points):
        cum.append(cum[-1] + haversine_miles(prev, cur))
    return cum


def interpolate(a: LatLon, b: LatLon, t: float) -> LatLon:
    """Linear interpolation in lat/lon. Accurate enough between dense polyline vertices."""
    return LatLon(a.lat + (b.lat - a.lat) * t, a.lon + (b.lon - a.lon) * t)


def locate(cum: Sequence[float], mile: float) -> tuple[int, float]:
    """Find the segment containing `mile`.

    Returns (i, t): the point lies between vertex i and i+1 at fraction t.
    Clamps to the ends of the line.
    """
    if mile <= 0 or len(cum) < 2:
        return 0, 0.0
    if mile >= cum[-1]:
        return len(cum) - 2, 1.0
    i = bisect_right(cum, mile) - 1
    seg = cum[i + 1] - cum[i]
    t = 0.0 if seg == 0 else (mile - cum[i]) / seg
    return i, t


def point_at_mile(points: Sequence[LatLon], cum: Sequence[float], mile: float) -> LatLon:
    if len(points) == 1:
        return points[0]
    i, t = locate(cum, mile)
    return interpolate(points[i], points[i + 1], t)


def slice_line(
    points: Sequence[LatLon], cum: Sequence[float], start_mile: float, end_mile: float
) -> list[LatLon]:
    """Sub-polyline between two mileposts, with interpolated end points."""
    out = [point_at_mile(points, cum, start_mile)]
    i0 = bisect_right(cum, start_mile)
    i1 = bisect_right(cum, end_mile)
    out.extend(points[i0:i1])
    end = point_at_mile(points, cum, end_mile)
    if out[-1] != end:
        out.append(end)
    return out


def bearing_deg(a: LatLon, b: LatLon) -> float:
    lat1, lat2 = math.radians(a.lat), math.radians(b.lat)
    dlon = math.radians(b.lon - a.lon)
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def destination(origin: LatLon, bearing: float, miles: float) -> LatLon:
    """Point reached travelling `miles` from origin on an initial bearing (great circle)."""
    d = miles / EARTH_RADIUS_MI
    br = math.radians(bearing)
    lat1, lon1 = math.radians(origin.lat), math.radians(origin.lon)
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(br))
    lon2 = lon1 + math.atan2(
        math.sin(br) * math.sin(d) * math.cos(lat1), math.cos(d) - math.sin(lat1) * math.sin(lat2)
    )
    return LatLon(math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def perpendicular_via(origin: LatLon, dest: LatLon, fraction: float) -> LatLon:
    """Via-point offset perpendicular to the straight origin→dest line at its midpoint.

    `fraction` is a signed share of the straight-line trip distance
    (positive = left of travel direction, negative = right).
    """
    total = haversine_miles(origin, dest)
    mid = interpolate(origin, dest, 0.5)
    side = bearing_deg(origin, dest) + (-90 if fraction > 0 else 90)
    return destination(mid, side, abs(fraction) * total)


def simplify(points: Sequence[LatLon], tolerance_deg: float) -> list[int]:
    """Ramer–Douglas–Peucker. Returns the indices of the vertices to keep.

    Iterative so very long polylines cannot hit the recursion limit.
    """
    n = len(points)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_deg * tolerance_deg
    while stack:
        s, e = stack.pop()
        a, b = points[s], points[e]
        dx, dy = b.lon - a.lon, b.lat - a.lat
        seg2 = dx * dx + dy * dy
        best, best_i = -1.0, -1
        for i in range(s + 1, e):
            p = points[i]
            if seg2 == 0:
                d2 = (p.lon - a.lon) ** 2 + (p.lat - a.lat) ** 2
            else:
                t = max(0.0, min(1.0, ((p.lon - a.lon) * dx + (p.lat - a.lat) * dy) / seg2))
                d2 = (p.lon - a.lon - t * dx) ** 2 + (p.lat - a.lat - t * dy) ** 2
            if d2 > best:
                best, best_i = d2, i
        if best > tol2:
            keep[best_i] = True
            stack.append((s, best_i))
            stack.append((best_i, e))
    return [i for i, k in enumerate(keep) if k]


def resample(points: Sequence[LatLon], cum: Sequence[float], step_miles: float) -> list[LatLon]:
    """Points every `step_miles` along the line (including both ends)."""
    total = cum[-1] if cum else 0.0
    if total == 0:
        return [points[0]] if points else []
    n = max(1, math.ceil(total / step_miles))
    return [point_at_mile(points, cum, total * k / n) for k in range(n + 1)]


def overlap_fraction(a: Sequence[LatLon], b: Sequence[LatLon], within_miles: float) -> float:
    """Share of points in `a` lying within `within_miles` of some point in `b`.

    Uses a lat/lon grid hash so it stays fast for routes with thousands of points.
    `b` should be densely sampled (spacing well below `within_miles`).
    """
    if not a or not b:
        return 0.0
    cell = within_miles / 69.0  # degrees of latitude per mile ≈ 1/69
    grid: dict[tuple[int, int], list[LatLon]] = {}
    for p in b:
        grid.setdefault((int(p.lat // cell), int(p.lon // cell)), []).append(p)
    hits = 0
    for p in a:
        ci, cj = int(p.lat // cell), int(p.lon // cell)
        # Longitude cells shrink with latitude; search a wider lon window to stay correct.
        span = max(1, math.ceil(1 / max(math.cos(math.radians(p.lat)), 0.2)))
        found = False
        for di in (-1, 0, 1):
            for dj in range(-span, span + 1):
                for q in grid.get((ci + di, cj + dj), ()):
                    if haversine_miles(p, q) <= within_miles:
                        found = True
                        break
                if found:
                    break
            if found:
                break
        hits += found
    return hits / len(a)
