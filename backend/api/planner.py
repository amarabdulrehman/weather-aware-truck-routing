"""Orchestrates one trip plan: routes → checkpoints → weather → scores → recommendation."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from django.core.cache import cache

from providers.base import NoRouteFound, ProviderError, RoutingProvider
from providers.weather_openmeteo import HourlySeries, OpenMeteoClient, horizon_end, nearest_hour
from routing_core.alternatives import VIA_OFFSETS, add_distinct, via_points
from routing_core.corridor import FRAME_HOURS, build_frames, corridor_grid, snap
from routing_core.geometry import simplify, slice_line
from routing_core.models import (
    Checkpoint,
    LatLon,
    RiskLevel,
    Route,
    RouteScore,
    ScoredCheckpoint,
    WeatherSample,
)
from routing_core.recommend import recommend
from routing_core.risk import classify
from routing_core.sampling import EtaMethod, RouteLine, place_checkpoints
from routing_core.scoring import Stretch, average_risk, risk_miles, stretches

log = logging.getLogger("api.planner")

LABELS = "ABC"
TARGET_ROUTES = 3
PLAN_TTL_S = 60 * 60
DISPLAY_TOLERANCE_DEG = 0.0003  # ~30 m; keeps route GeoJSON small without visible change


class PlanError(Exception):
    """Request is valid JSON but can't be planned (e.g. beyond forecast horizon)."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


@dataclass(slots=True)
class PlanRequest:
    origin: LatLon
    destination: LatLon
    origin_label: str
    destination_label: str
    depart_at: datetime
    load_lb: float
    interval_miles: int


@dataclass(slots=True)
class Timer:
    stages: dict[str, float] = field(default_factory=dict)
    _t: float = field(default_factory=time.perf_counter)

    def lap(self, name: str) -> None:
        now = time.perf_counter()
        self.stages[name] = round((now - self._t) * 1000)
        self._t = now


# ---------------------------------------------------------------- routes


async def find_routes(provider: RoutingProvider, req: PlanRequest) -> tuple[list[Route], list[str]]:
    """Up to three DISTINCT routes. Generates extra ones via perpendicular via-points."""
    warnings: list[str] = []
    primary = await provider.get_routes(
        req.origin, req.destination, req.depart_at, req.load_lb, alternatives=TARGET_ROUTES - 1
    )
    routes = add_distinct([], primary, TARGET_ROUTES)
    for offsets in VIA_OFFSETS:
        if len(routes) >= TARGET_ROUTES:
            break
        vias = via_points(req.origin, req.destination, offsets)
        results = await asyncio.gather(
            *(
                provider.get_routes(
                    req.origin, req.destination, req.depart_at, req.load_lb, via=v, alternatives=0
                )
                for v in vias
            ),
            return_exceptions=True,
        )
        extra: list[Route] = []
        for res in results:
            if isinstance(res, ProviderError):
                log.info("via-point route skipped: %s", res.message)
            elif isinstance(res, BaseException):
                raise res
            else:
                extra.extend(res)
        # Prefer the faster detours first.
        routes = add_distinct(routes, sorted(extra, key=lambda r: r.duration_s), TARGET_ROUTES)
    if not routes:
        raise NoRouteFound()
    if len(routes) < TARGET_ROUTES:
        n = len(routes)
        warnings.append(
            f"Only {n} distinct route{'s' if n != 1 else ''} exist{'s' if n == 1 else ''} "
            "for this trip."
        )
    return routes, warnings


# ---------------------------------------------------------------- scoring


@dataclass(slots=True)
class ScoredRoute:
    id: str
    label: str
    route: Route
    line: RouteLine
    eta_method: EtaMethod
    checkpoints: list[ScoredCheckpoint]
    parts: list[Stretch]
    score: RouteScore


def lookup_sample(
    series: dict[LatLon, HourlySeries], p: LatLon, t: datetime
) -> WeatherSample | None:
    s = series.get(snap(p))
    return s.at(t) if s else None


def score_route(
    idx: int,
    route: Route,
    line: RouteLine,
    checkpoints: Sequence[Checkpoint],
    eta_method: EtaMethod,
    series: dict[LatLon, HourlySeries],
    load_lb: float,
) -> ScoredRoute:
    scored: list[ScoredCheckpoint] = []
    for cp in checkpoints:
        sample = lookup_sample(series, cp.point, cp.eta)
        if sample is None:
            raise PlanError(
                f"No forecast is available for mile {cp.mile:.0f} at "
                f"{cp.eta:%Y-%m-%d %H:%M} UTC. Try an earlier departure."
            )
        scored.append(ScoredCheckpoint(cp, sample, classify(sample, load_lb)))
    parts = stretches(scored)
    label = LABELS[idx]
    score = RouteScore(
        route_id=label.lower(),
        label=label,
        risk_miles=risk_miles(parts),
        average_risk=average_risk(parts, scored),
        duration_s=route.duration_s,
    )
    return ScoredRoute(label.lower(), label, route, line, eta_method, scored, parts, score)


# ---------------------------------------------------------------- serialisation


def _coords(points: Sequence[LatLon]) -> list[list[float]]:
    return [[round(p.lon, 5), round(p.lat, 5)] for p in points]


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def route_payload(sr: ScoredRoute) -> dict[str, Any]:
    keep = simplify(sr.line.points, DISPLAY_TOLERANCE_DEG)
    pts = [sr.line.points[i] for i in keep]
    cum = [sr.line.cum[i] for i in keep]
    segments = [
        {
            "from_mile": round(s.start_mile, 2),
            "to_mile": round(s.end_mile, 2),
            "level": s.level.key,
            "coordinates": _coords(slice_line(pts, cum, s.start_mile, s.end_mile)),
        }
        for s in sr.parts
    ]
    score = sr.score
    return {
        "id": sr.id,
        "label": sr.label,
        "provider": sr.route.provider,
        "via_generated": sr.route.via is not None,
        "geometry": {"type": "LineString", "coordinates": _coords(pts)},
        "segments": segments,
        "distance_miles": round(sr.line.total_miles, 1),
        "duration_s": round(sr.route.duration_s),
        "depart_utc": _iso(sr.route.depart_at),
        "arrive_utc": _iso(sr.route.depart_at + timedelta(seconds=sr.route.duration_s)),
        "eta_method": sr.eta_method,
        "risk_miles": {lvl.key: round(m, 1) for lvl, m in score.risk_miles.items()},
        "average_risk": round(score.average_risk, 2),
        "checkpoints": [
            {
                "mile": round(c.checkpoint.mile, 1),
                "lat": round(c.checkpoint.point.lat, 5),
                "lon": round(c.checkpoint.point.lon, 5),
                "eta_utc": _iso(c.checkpoint.eta),
                "wind_mph": round(c.weather.wind_mph, 1),
                "gust_mph": round(c.weather.gust_mph, 1),
                "rain_in_hr": round(c.weather.rain_in_hr, 3),
                "snow_in_hr": round(c.weather.snow_in_hr, 3),
                "level": c.classification.level.key,
                "level_score": int(c.classification.level),
                "reasons": list(c.classification.reasons),
            }
            for c in sr.checkpoints
        ],
    }


# ---------------------------------------------------------------- entry points


async def plan_trip(
    req: PlanRequest,
    provider: RoutingProvider,
    weather: OpenMeteoClient,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    timer = Timer()

    routes, warnings = await find_routes(provider, req)
    timer.lap("routing")

    sampled = []
    for r in routes:
        line = RouteLine.from_route(r)
        cps, method = place_checkpoints(r, line, req.interval_miles)
        sampled.append((r, line, cps, method))
    latest = max(cp.eta for *_, cps, _ in sampled for cp in cps)
    if nearest_hour(latest) > horizon_end(now):
        raise PlanError(
            "This trip ends beyond the ~16-day weather forecast horizon "
            f"(arrival {latest:%Y-%m-%d %H:%M} UTC). Choose an earlier departure."
        )
    points = [snap(cp.point) for *_, cps, _ in sampled for cp in cps]
    timer.lap("sampling")

    series = await weather.series_for(points, latest, now=now)
    timer.lap("weather")

    scored = [
        score_route(i, r, line, cps, method, series, req.load_lb)
        for i, (r, line, cps, method) in enumerate(sampled)
    ]
    rec = recommend([s.score for s in scored])
    best = next(s for s in scored if s.id == rec.best.route_id)
    payload_routes = [route_payload(s) for s in scored]
    timer.lap("scoring")

    no_travel = [
        {
            "mile": round(c.checkpoint.mile, 1),
            "eta_utc": _iso(c.checkpoint.eta),
            "reasons": list(c.classification.reasons),
        }
        for c in best.checkpoints
        if c.classification.level == RiskLevel.NO_TRAVEL
    ]

    plan_id = uuid.uuid4().hex
    await cache.aset(
        f"plan:{plan_id}",
        {"lines": [s.line for s in scored], "depart_at": req.depart_at, "load_lb": req.load_lb},
        PLAN_TTL_S,
    )
    log.info(
        "plan %s: %d routes, %d checkpoints, timings(ms)=%s",
        plan_id[:8],
        len(scored),
        len(points),
        timer.stages,
    )
    return {
        "plan_id": plan_id,
        "routes": payload_routes,
        "recommended_route_id": rec.best.route_id,
        "recommendation_explanation": rec.explanation,
        "deciding_factor": rec.deciding_key,
        "not_recommended": rec.all_no_travel,
        "no_travel_checkpoints": no_travel if rec.all_no_travel else [],
        "warnings": warnings,
        "routing_provider": provider.name,
        "forecast_horizon_utc": _iso(horizon_end(now)),
        "timings_ms": timer.stages,
    }


async def corridor_forecast(
    plan_id: str, weather: OpenMeteoClient, now: datetime | None = None
) -> dict[str, Any]:
    """All 49 hourly heatmap frames (0–48 h after departure) for a stored plan."""
    now = now or datetime.now(UTC)
    plan = await cache.aget(f"plan:{plan_id}")
    if plan is None:
        raise PlanError("This plan has expired. Please plan the trip again.", status=404)
    timer = Timer()
    grid = corridor_grid(plan["lines"])
    points = grid.points
    start = nearest_hour(plan["depart_at"])
    until = min(start + timedelta(hours=FRAME_HOURS - 1), horizon_end(now))
    series = await weather.series_for(points, until, now=now)
    timer.lap("weather")

    def lookup(p: LatLon, t: datetime) -> WeatherSample | None:
        # Lattice points are fetched as-is (not snapped) to keep spacing uniform.
        s = series.get(p)
        return s.at(t) if s else None

    frames = build_frames(points, start, plan["load_lb"], lookup, FRAME_HOURS)
    timer.lap("frames")
    log.info("corridor %s: %d points, timings(ms)=%s", plan_id[:8], len(points), timer.stages)
    return {
        "start_utc": _iso(frames.start_utc),
        "hours": frames.hours,
        "cell_miles": grid.cell_miles,
        "mid_lat": grid.mid_lat,
        "points": [v for p in frames.points for v in (round(p.lon, 4), round(p.lat, 4))],
        "risk": frames.risk,
        "wind_level": frames.wind_level,
        "rain_level": frames.rain_level,
        "snow_level": frames.snow_level,
        "wind": frames.wind,
        "gust": frames.gust,
        "rain": frames.rain,
        "snow": frames.snow,
        "timings_ms": timer.stages,
    }
