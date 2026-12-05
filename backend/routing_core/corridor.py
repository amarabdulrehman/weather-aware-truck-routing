"""Heatmap grid around the trip corridor and its 0–48 h hourly risk frames."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from .geometry import haversine_miles, resample
from .models import LatLon, WeatherSample
from .risk import classify
from .sampling import RouteLine

GRID_DEG = 0.05  # ~5 km: close to the forecast model grid; also the weather cache key
DEFAULT_CELL_MILES = 12.0
BAND_MILES = 30.0  # heatmap covers everything within ±30 mi of any route
MAX_POINTS = 500
FRAME_HOURS = 49  # hour offsets 0..48 inclusive
MISSING = -1
_MILES_PER_DEG_LAT = 69.05


def snap(p: LatLon, grid: float = GRID_DEG) -> LatLon:
    return LatLon(round(round(p.lat / grid) * grid, 4), round(round(p.lon / grid) * grid, 4))


@dataclass(frozen=True, slots=True)
class CorridorGrid:
    """A UNIFORM lattice (equal spacing in miles) clipped to the corridor band.

    Uniform spacing matters: MapLibre's heatmap sums overlapping kernels, so an
    uneven point density would read as higher risk. With a lattice, a field of
    equal weights renders as equal density (see frontend heatmap calibration).
    """

    points: list[LatLon]
    cell_miles: float
    mid_lat: float


def _route_hash(
    lines: Sequence[RouteLine], step: float, cell_lat: float, cell_lon: float
) -> dict[tuple[int, int], list[LatLon]]:
    grid: dict[tuple[int, int], list[LatLon]] = {}
    for line in lines:
        for p in resample(line.points, line.cum, step):
            grid.setdefault((int(p.lat // cell_lat), int(p.lon // cell_lon)), []).append(p)
    return grid


def _lattice(lines: Sequence[RouteLine], cell: float, band: float, mid_lat: float) -> list[LatLon]:
    lon_mi = _MILES_PER_DEG_LAT * max(math.cos(math.radians(mid_lat)), 0.2)
    dlat, dlon = cell / _MILES_PER_DEG_LAT, cell / lon_mi
    hlat, hlon = band / _MILES_PER_DEG_LAT, band / lon_mi
    near = _route_hash(lines, cell / 2, hlat, hlon)
    lats = [p.lat for ln in lines for p in ln.points]
    lons = [p.lon for ln in lines for p in ln.points]
    lat0 = math.floor((min(lats) - hlat) / dlat) * dlat
    lon0 = math.floor((min(lons) - hlon) / dlon) * dlon
    rows = math.ceil((max(lats) + hlat - lat0) / dlat) + 1
    cols = math.ceil((max(lons) + hlon - lon0) / dlon) + 1
    out: list[LatLon] = []
    for i in range(rows):
        for j in range(cols):
            p = LatLon(round(lat0 + i * dlat, 4), round(lon0 + j * dlon, 4))
            ci, cj = int(p.lat // hlat), int(p.lon // hlon)
            if any(
                haversine_miles(p, q) <= band
                for di in (-1, 0, 1)
                for dj in (-1, 0, 1)
                for q in near.get((ci + di, cj + dj), ())
            ):
                out.append(p)
    return out


def corridor_grid(
    lines: Sequence[RouteLine],
    cell_miles: float = DEFAULT_CELL_MILES,
    band_miles: float = BAND_MILES,
    max_points: int = MAX_POINTS,
) -> CorridorGrid:
    """Lattice points within `band_miles` of any route, at most `max_points`.

    Widens the cell size until the cap is met, so long trips stay cheap.
    """
    lats = [p.lat for ln in lines for p in ln.points]
    mid_lat = (min(lats) + max(lats)) / 2
    cell = cell_miles
    pts = _lattice(lines, cell, band_miles, mid_lat)
    while len(pts) > max_points:
        cell *= 1.15
        pts = _lattice(lines, cell, band_miles, mid_lat)
    return CorridorGrid(pts, round(cell, 3), round(mid_lat, 4))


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
