"""HERE Routing API v8 adapter (fallback provider), truck mode.

Verified against the official OpenAPI spec v8.166.1:
https://docs.here.com/routing/openapi/router-v8-openapi.yml
- `vehicle[grossWeight]`: integer kilograms (`truck[...]` is deprecated).
- `summary.duration` seconds, `summary.length` meters, `polyline` flexible polyline.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import flexpolyline
import httpx

from routing_core.models import LatLon, ProgressPoint, Route

from .base import NoRouteFound, ProviderError, lb_to_kg
from .http import UpstreamClientError, get_json

BASE_URL = "https://router.hereapi.com/v8/routes"
SERVICE = "HERE routing"


def _loc(p: LatLon) -> str:
    return f"{p.lat:.6f},{p.lon:.6f}"


def parse_routes(data: dict[str, Any], depart_at: datetime, via: LatLon | None) -> list[Route]:
    out: list[Route] = []
    for r in data.get("routes", []):
        points: list[LatLon] = []
        progress: list[ProgressPoint] = []
        distance = duration = 0.0
        for section in r.get("sections", []):
            # Section boundaries give exact cumulative times (one per via stop).
            progress.append(ProgressPoint(len(points), duration))
            points.extend(
                LatLon(lat, lon) for lat, lon, *_ in flexpolyline.decode(section["polyline"])
            )
            distance += section["summary"]["length"]
            duration += section["summary"]["duration"]
        if len(points) < 2:
            continue
        progress.append(ProgressPoint(len(points) - 1, duration))
        out.append(
            Route(
                geometry=points,
                distance_m=distance,
                duration_s=duration,
                depart_at=depart_at,
                provider="here",
                progress=progress if via else [],
                via=via,
            )
        )
    return out


class HereRouting:
    name = "here"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        if not api_key:
            raise ProviderError("HERE API key is not configured.", status=500)
        self._client = client
        self._key = api_key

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
        params: list[tuple[str, str]] = [
            ("apiKey", self._key),
            ("transportMode", "truck"),
            ("origin", _loc(origin)),
            ("destination", _loc(destination)),
            ("departureTime", depart_at.isoformat(timespec="seconds")),
            ("alternatives", "0" if via else str(alternatives)),
            ("return", "polyline,summary"),
            ("vehicle[grossWeight]", str(lb_to_kg(weight_lb))),
        ]
        if via:
            params.append(("via", _loc(via)))
        try:
            data = await get_json(self._client, BASE_URL, service=SERVICE, params=params)
        except UpstreamClientError as exc:
            raise ProviderError(f"{SERVICE} rejected the request.") from exc
        routes = parse_routes(data, depart_at, via)
        if not routes:
            raise NoRouteFound()
        return routes
