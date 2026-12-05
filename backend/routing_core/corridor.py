"""Heatmap grid around the trip corridor and its 0–48 h hourly risk frames."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from .geometry import bearing_deg, destination, haversine_miles, point_at_mile
from .models import LatLon, WeatherSample
from .risk import classify
from .sampling import RouteLine

GRID_DEG = 0.05  # ~5 km: close to the forecast model grid; also the weather cache key
DEFAULT_SPACING_MILES = 12.0
OFFSETS_MILES = (0.0, 15.0, -15.0, 30.0, -30.0)
MAX_POINTS = 400
FRAME_HOURS = 49  # hour offsets 0..48 inclusive
MISSING = -1


def snap(p: LatLon, grid: float = GRID_DEG) -> LatLon:
    return LatLon(round(round(p.lat / grid) * grid, 4), round(round(p.lon / grid) * grid, 4))


def _local_bearing(line: RouteLine, mile: float) -> float:
    a = point_at_mile(line.points, line.cum, max(0.0, mile - 1.0))
    b = point_at_mile(line.points, line.cum, min(line.total_miles, mile + 1.0))
    return bearing_deg(a, b) if haversine_miles(a, b) > 0 else 0.0


def _grid_once(lines: Sequence[RouteLine], spacing: float) -> list[LatLon]:
    seen: dict[LatLon, None] = {}
    for line in lines:
        total = line.total_miles
        miles = [k * spacing for k in range(int(total // spacing) + 1)]
        if total - miles[-1] > spacing / 3:
            miles.append(total)
        for mile in miles:
            center = point_at_mile(line.points, line.cum, mile)
            heading = _local_bearing(line, mile)
            for off in OFFSETS_MILES:
                p = (
                    center
                    if off == 0
                    else destination(center, heading + (90 if off > 0 else -90), abs(off))
                )
                seen.setdefault(snap(p), None)
    return list(seen)


def corridor_grid(
    lines: Sequence[RouteLine],
    spacing_miles: float = DEFAULT_SPACING_MILES,
    max_points: int = MAX_POINTS,
) -> list[LatLon]:
    """Deduplicated points along and beside every route, at most `max_points`.

    Widens the along-route spacing until the cap is met, so long trips stay cheap.
    """
    spacing = spacing_miles
    pts = _grid_once(lines, spacing)
    while len(pts) > max_points:
        spacing *= 1.25
        pts = _grid_once(lines, spacing)
    return pts


@dataclass(frozen=True, slots=True)
class Frames:
    """Column-oriented hourly frames: index [hour * n_points + point]."""

    start_utc: datetime
    hours: int
    points: list[LatLon]
    risk: list[int]
    wind_level: list[int]
    rain_level: list[int]
    snow_level: list[int]
    wind: list[float]
    gust: list[float]
    rain: list[float]
    snow: list[float]


def build_frames(
    points: Sequence[LatLon],
    start_utc: datetime,
    load_lb: float,
    lookup: Callable[[LatLon, datetime], WeatherSample | None],
    hours: int = FRAME_HOURS,
) -> Frames:
    """Classify every grid point for every hour with the SAME rules as checkpoints."""
    n = len(points)
    size = n * hours
    risk = [MISSING] * size
    wl = [MISSING] * size
    rl = [MISSING] * size
    sl = [MISSING] * size
    wind = [0.0] * size
    gust = [0.0] * size
    rain = [0.0] * size
    snow = [0.0] * size
    for h in range(hours):
        t = start_utc + timedelta(hours=h)
        for i, p in enumerate(points):
            sample = lookup(p, t)
            if sample is None:
                continue
            c = classify(sample, load_lb)
            k = h * n + i
            risk[k], wl[k], rl[k], sl[k] = (
                int(c.level),
                int(c.wind_level),
                int(c.rain_level),
                int(c.snow_level),
            )
            wind[k] = round(sample.wind_mph, 1)
            gust[k] = round(sample.gust_mph, 1)
            rain[k] = round(sample.rain_in_hr, 3)
            snow[k] = round(sample.snow_in_hr, 3)
    return Frames(start_utc, hours, list(points), risk, wl, rl, sl, wind, gust, rain, snow)
