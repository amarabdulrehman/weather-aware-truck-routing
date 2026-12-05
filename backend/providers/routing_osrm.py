"""OSRM public demo server: DEV-MODE MOCK ONLY.

Car profile, ignores load weight, fair-use only. Used when no TomTom key is set so
the app can run end to end locally. Never the production provider.
Docs: https://project-osrm.org/docs/v5.24.0/api/#route-service
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx
import polyline

from routing_core.models import LatLon, ProgressPoint, Route

from .base import NoRouteFound
from .http import UpstreamClientError, get_json

BASE_URL = "https://router.project-osrm.org/route/v1/driving"
SERVICE = "OSRM demo routing"


def parse_routes(data: dict[str, Any], depart_at: datetime, via: LatLon | None) -> list[Route]:
    if data.get("code") != "Ok":
        raise NoRouteFound(str(data.get("message", "")))
    out: list[Route] = []
    for r in data["routes"]:
        pts = [LatLon(lat, lon) for lat, lon in polyline.decode(r["geometry"], 6)]
        durations = [d for leg in r["legs"] for d in leg.get("annotation", {}).get("duration", [])]
        progress: list[ProgressPoint] = []
        total = sum(durations)
        if len(durations) == len(pts) - 1 and total > 0:
            # Segment durations exclude turn penalties; scale so the last point
            # matches the route's total duration.
            k = float(r["duration"]) / total
            t = 0.0
            progress.append(ProgressPoint(0, 0.0))
            for i, d in enumerate(durations, start=1):
                t += d * k
                progress.append(ProgressPoint(i, t))
        out.append(
            Route(
                geometry=pts,
                distance_m=float(r["distance"]),
                duration_s=float(r["duration"]),
                depart_at=depart_at,
                provider="osrm-dev",
                progress=progress,
                via=via,
            )
        )
    return out


class OsrmRouting:
    name = "osrm-dev"

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get_routes(
        self,
        origin: LatLon,
        destination: LatLon,
        depart_at: datetime,
        weight_lb: float,
        *,
        via: LatLon | None = None,
        alternatives: int = 2,
    ) -> list[Route]:
        stops = [origin, *([via] if via else []), destination]
        coords = ";".join(f"{p.lon:.6f},{p.lat:.6f}" for p in stops)
        params = {
            "alternatives": "false" if via else str(alternatives),
            "overview": "full",
            "geometries": "polyline6",
            "annotations": "duration",
        }
        try:
            data = await get_json(
                self._client, f"{BASE_URL}/{coords}", service=SERVICE, params=params
            )
        except UpstreamClientError as exc:
            raise NoRouteFound() from exc
        return parse_routes(data, depart_at, via)
