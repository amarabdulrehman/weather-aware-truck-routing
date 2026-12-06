"""Outbound HTTP with timeouts and a small retry/backoff policy."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from .base import ProviderError, ProviderTimeout

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = httpx.Timeout(12.0, connect=5.0)
RETRIES = 2
BACKOFF_S = 0.4
_RETRY_STATUS = {429, 500, 502, 503, 504}


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=DEFAULT_TIMEOUT,
        headers={"User-Agent": "truck-weather-routing/1.0"},
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
    )


async def get_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    service: str,
    params: Any = None,
    headers: dict[str, str] | None = None,
    retries: int = RETRIES,
) -> Any:
    """GET and decode JSON. Retries timeouts, connection errors, 429 and 5xx with backoff.

    Raises ProviderTimeout / ProviderError with user-safe messages. 4xx responses
    other than 429 are returned to the caller as ProviderError carrying the body,
    because they usually mean "bad input" rather than "try again".
    """
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = await client.get(url, params=params, headers=headers)
        except httpx.TimeoutException as exc:
            last = exc
        except httpx.TransportError as exc:
            last = exc
        else:
            if resp.status_code < 400:
                return resp.json()
            if resp.status_code not in _RETRY_STATUS:
                raise UpstreamClientError(service, resp)
            last = UpstreamClientError(service, resp)
        if attempt < retries:
            await asyncio.sleep(BACKOFF_S * (2**attempt))
    # Include the upstream body: e.g. Open-Meteo's 429 says which limit (minute/hour/day) was hit.
    detail = last.body if isinstance(last, UpstreamClientError) else ""
    log.warning("%s failed after %d attempts: %r %s", service, retries + 1, last, detail)
    if isinstance(last, httpx.TimeoutException):
        raise ProviderTimeout(service)
    if isinstance(last, UpstreamClientError) and last.status_code == 429:
        raise ProviderError(f"{service} rate limit reached. Please try again shortly.", status=503)
    raise ProviderError(f"{service} is unavailable right now. Please try again.")


class UpstreamClientError(ProviderError):
    def __init__(self, service: str, resp: httpx.Response) -> None:
        self.status_code = resp.status_code
        try:
            self.body: Any = resp.json()
        except ValueError:
            self.body = resp.text[:500]
        super().__init__(f"{service} rejected the request (HTTP {resp.status_code}).")
