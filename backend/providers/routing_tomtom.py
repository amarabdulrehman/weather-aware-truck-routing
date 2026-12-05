"""TomTom Routing API (Calculate Route) adapter, truck mode.

Docs: https://docs.tomtom.com/routing-api/documentation/tomtom-maps/calculate-route
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from routing_core.models import LatLon, ProgressPoint, Route

from .base import NoRouteFound, ProviderError, lb_to_kg
from .http import UpstreamClientError, get_json

BASE_URL = "https://api.tomtom.com/routing/1/calculateRoute"
SERVICE = "TomTom routing"


def _loc(p: LatLon) -> str:
    return f"{p.lat:.6f},{p.lon:.6f}"


def build_params(
    key: str, depart_at: datetime, weight_lb: float, alternatives: int
) -> list[tuple[str, str]]:
    params = [
        ("key", key),
        ("travelMode", "truck"),
        ("vehicleWeight", str(lb_to_kg(weight_lb))),
        ("vehicleCommercial", "true"),
        ("maxAlternatives", str(alternatives)),
        # Explicit offset: without one TomTom assumes the origin's local time.
        ("departAt", depart_at.isoformat(timespec="seconds")),
        ("routeRepresentation", "polyline"),
        ("computeTravelTimeFor", "all"),
        ("extendedRouteRepresentation", "travelTime"),
        ("traffic", "true"),
    ]
    if alternatives > 0:
        # A real call showed TomTom returns 400 BAD_INPUT ("maxAlternative must be greater
        # than 0 when alternativeType is set") for via-point requests otherwise.
        params.append(("alternativeType", "anyRoute"))
    return params


def parse_routes(data: dict[str, Any], depart_at: datetime, via: LatLon | None) -> list[Route]:
    routes: list[Route] = []
    for r in data.get("routes", []):
        points = [LatLon(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]]
        progress = [
            ProgressPoint(int(p["pointIndex"]), float(p["travelTimeInSeconds"]))
            for p in r.get("progress", [])
            if "travelTimeInSeconds" in p
        ]
        s = r["summary"]
        routes.append(
            Route(
                geometry=points,
                distance_m=float(s["lengthInMeters"]),
                duration_s=float(s["travelTimeInSeconds"]),
                depart_at=depart_at,
                provider="tomtom",
                progress=progress,
                via=via,
            )
        )
    return routes


class TomTomRouting:
    name = "tomtom"

    def __init__(self, client: httpx.AsyncClient, api_key: str) -> None:
        if not api_key:
            raise ProviderError("TomTom API key is not configured.", status=500)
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
        stops = [origin, *([via] if via else []), destination]
        url = f"{BASE_URL}/{':'.join(_loc(p) for p in stops)}/json"
        params = build_params(self._key, depart_at, weight_lb, 0 if via else alternatives)
        try:
            data = await get_json(self._client, url, service=SERVICE, params=params)
        except UpstreamClientError as exc:
            detail = ""
            if isinstance(exc.body, dict):
                detail = (exc.body.get("detailedError") or {}).get("message", "") or str(
                    (exc.body.get("error") or {}).get("description", "")
                )
            if exc.status_code == 400 and "NO_ROUTE" in str(exc.body).upper():
                raise NoRouteFound() from exc
            raise ProviderError(f"{SERVICE} rejected the request. {detail}".strip()) from exc
        routes = parse_routes(data, depart_at, via)
        if not routes:
            raise NoRouteFound()
        return routes
