"""HTTP endpoints.

These are Django *async* views so outbound API calls run concurrently on the event
loop. DRF's APIView is sync-only, so DRF is used for request validation
(serializers) while the views themselves are native async functions.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from rest_framework import serializers

from providers.base import ProviderError
from providers.geocode import Geocoder
from providers.http import make_client
from providers.weather_openmeteo import OpenMeteoClient
from routing_core.models import LatLon

from .planner import PlanError, PlanRequest, corridor_forecast, plan_trip
from .routing import build_routing_provider
from .serializers import CorridorSerializer, GeocodeSerializer, PlanSerializer

log = logging.getLogger("api.views")


def weather_client(client: httpx.AsyncClient) -> OpenMeteoClient:
    return OpenMeteoClient(
        client,
        base_url=settings.OPEN_METEO_URL,
        proxy_token=settings.OPEN_METEO_PROXY_TOKEN,
        api_key=settings.OPEN_METEO_API_KEY,
    )


def error(message: str, status: int, fields: Any = None) -> JsonResponse:
    body: dict[str, Any] = {"error": message}
    if fields:
        body["fields"] = fields
    return JsonResponse(body, status=status)


_GENERIC = ("This field", "A valid", "Ensure", "Enter", "Datetime", "Must be", '"')


def first_message(errors: Any, field: str = "") -> str:
    """Flatten DRF's nested error dict into the first human-readable message.

    Our own validation messages are complete sentences; DRF's generic ones
    ("This field is required.") get the field name prefixed.
    """
    if isinstance(errors, dict) and errors:
        key, val = next(iter(errors.items()))
        name = "" if key == "non_field_errors" else key
        return first_message(val, f"{field} {name}".strip())
    if isinstance(errors, list) and errors:
        return first_message(errors[0], field)
    msg = str(errors)
    if field and msg.startswith(_GENERIC):
        return f"{field.replace('_', ' ').capitalize()}: {msg}"
    return msg


def parse_body(request: HttpRequest) -> Any:
    try:
        return json.loads(request.body or b"{}")
    except json.JSONDecodeError as exc:
        raise serializers.ValidationError("Request body must be valid JSON.") from exc


async def guarded(fn: Callable[[], Awaitable[JsonResponse]]) -> JsonResponse:
    """Map known failures to friendly JSON errors; never leak a 500 for provider issues."""
    try:
        return await fn()
    except serializers.ValidationError as exc:
        return error(first_message(exc.detail), 400, exc.detail)
    except PlanError as exc:
        return error(exc.message, exc.status)
    except ProviderError as exc:
        return error(exc.message, exc.status)


@require_GET
async def health(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok", "routing_provider": settings.ROUTING_PROVIDER})


@require_GET
async def geocode(request: HttpRequest) -> JsonResponse:
    async def run() -> JsonResponse:
        s = GeocodeSerializer(data=request.GET)
        s.is_valid(raise_exception=True)
        async with make_client() as client:
            results = await Geocoder(client, settings.TOMTOM_API_KEY).search(s.validated_data["q"])
        return JsonResponse({"results": results})

    return await guarded(run)


@require_POST
async def plan(request: HttpRequest) -> JsonResponse:
    async def run() -> JsonResponse:
        s = PlanSerializer(data=parse_body(request))
        s.is_valid(raise_exception=True)
        v = s.validated_data
        req = PlanRequest(
            origin=LatLon(v["origin"]["lat"], v["origin"]["lon"]),
            destination=LatLon(v["destination"]["lat"], v["destination"]["lon"]),
            origin_label=v["origin"]["label"],
            destination_label=v["destination"]["label"],
            depart_at=v["depart_at"],
            load_lb=v["load_weight_lb"],
            interval_miles=v["interval_miles"],
        )
        async with make_client() as client:
            result = await plan_trip(req, build_routing_provider(client), weather_client(client))
        return JsonResponse(result)

    return await guarded(run)


@require_POST
async def corridor(request: HttpRequest) -> JsonResponse:
    async def run() -> JsonResponse:
        s = CorridorSerializer(data=parse_body(request))
        s.is_valid(raise_exception=True)
        async with make_client() as client:
            result = await corridor_forecast(s.validated_data["plan_id"], weather_client(client))
        return JsonResponse(result)

    return await guarded(run)
