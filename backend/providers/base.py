"""Provider interfaces and errors. Adapters translate vendor responses into routing_core models."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from routing_core.models import LatLon, Route


class ProviderError(Exception):
    """An upstream API failed. `message` is safe to show to end users."""

    def __init__(self, message: str, *, status: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


class ProviderTimeout(ProviderError):
    def __init__(self, service: str) -> None:
        super().__init__(
            f"{service} took too long to respond. Please try again in a moment.", status=504
        )


class NoRouteFound(ProviderError):
    def __init__(self, detail: str = "") -> None:
        msg = "No truck route could be found between these places."
        super().__init__(f"{msg} {detail}".strip(), status=422)


class RoutingProvider(Protocol):
    name: str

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
        """Up to `alternatives + 1` routes, primary first. `via` forces a waypoint."""
        ...


LB_TO_KG = 0.45359237


def lb_to_kg(lb: float) -> int:
    return round(lb * LB_TO_KG)
