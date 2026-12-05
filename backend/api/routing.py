"""Pick the routing provider from settings, with automatic fallback."""

from __future__ import annotations

import logging
from datetime import datetime

import httpx
from django.conf import settings

from providers.base import NoRouteFound, ProviderError, RoutingProvider
from providers.routing_here import HereRouting
from providers.routing_osrm import OsrmRouting
from providers.routing_tomtom import TomTomRouting
from routing_core.models import LatLon, Route

log = logging.getLogger("api.routing")


class FallbackRouting:
    """Try providers in order; move on when one fails for reasons other than 'no route'."""

    def __init__(self, providers: list[RoutingProvider]) -> None:
        self._providers = providers
        self.name = providers[0].name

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
        last: ProviderError | None = None
        for p in self._providers:
            try:
                routes = await p.get_routes(
                    origin, destination, depart_at, weight_lb, via=via, alternatives=alternatives
                )
                self.name = p.name
                return routes
            except NoRouteFound:
                raise
            except ProviderError as exc:
                log.warning("routing provider %s failed: %s", p.name, exc.message)
                last = exc
        assert last is not None
        raise last


def build_routing_provider(client: httpx.AsyncClient) -> RoutingProvider:
    kind = settings.ROUTING_PROVIDER
    chain: list[RoutingProvider] = []
    if kind == "osrm":
        return OsrmRouting(client)
    if kind == "tomtom" and settings.TOMTOM_API_KEY:
        chain.append(TomTomRouting(client, settings.TOMTOM_API_KEY))
    if settings.HERE_API_KEY:
        chain.append(HereRouting(client, settings.HERE_API_KEY))
    if kind == "here" and chain and chain[0].name != "here":
        chain.reverse()
    if not chain:
        raise ProviderError("No routing provider is configured on the server.", status=500)
    return chain[0] if len(chain) == 1 else FallbackRouting(chain)
