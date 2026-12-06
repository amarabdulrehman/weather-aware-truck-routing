"""Open-Meteo hourly forecast client with batching, chunking and caching.

Docs: https://open-meteo.com/en/docs
Units requested: wind mph, precipitation inch (snowfall also returned in inches;
verified with a real call, see docs/DECISIONS.md). Hourly rain/showers/snowfall are
sums over the PRECEDING hour, i.e. in/hr.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from django.core.cache import cache

from routing_core.models import LatLon, WeatherSample

from .http import get_json

log = logging.getLogger(__name__)

BASE_URL = "https://api.open-meteo.com/v1/forecast"
SERVICE = "Open-Meteo weather"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,precipitation"
CHUNK_SIZE = 50
MAX_CONCURRENT = 6
CACHE_TTL_S = 30 * 60
MAX_FORECAST_DAYS = 16
_DAY_BUCKETS = (3, 7, MAX_FORECAST_DAYS)


def utc_midnight(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def horizon_end(now: datetime) -> datetime:
    """Last forecast hour available: today 00:00 UTC + 16 days − 1 h."""
    return utc_midnight(now) + timedelta(days=MAX_FORECAST_DAYS) - timedelta(hours=1)


def nearest_hour(t: datetime) -> datetime:
    t = t.astimezone(UTC)
    base = t.replace(minute=0, second=0, microsecond=0)
    return base + timedelta(hours=1) if t - base >= timedelta(minutes=30) else base


@dataclass(frozen=True, slots=True)
class HourlySeries:
    start: datetime  # UTC timestamp of index 0
    wind: list[float | None]
    gust: list[float | None]
    rain: list[float | None]  # rain + showers, in/hr
    snow: list[float | None]  # in/hr

    @property
    def end(self) -> datetime:
        return self.start + timedelta(hours=len(self.wind) - 1)

    def at(self, t: datetime) -> WeatherSample | None:
        """Sample for the forecast hour nearest to `t`; None if outside the series."""
        idx = round((nearest_hour(t) - self.start).total_seconds() / 3600)
        if not 0 <= idx < len(self.wind):
            return None
        wind, rain, snow = self.wind[idx], self.rain[idx], self.snow[idx]
        if wind is None or rain is None or snow is None:
            return None
        gust = self.gust[idx]
        return WeatherSample(
            wind_mph=wind,
            gust_mph=gust if gust is not None else wind,
            rain_in_hr=rain,
            snow_in_hr=snow,
        )


def _sum(a: float | None, b: float | None) -> float | None:
    if a is None and b is None:
        return None
    # Round to API precision so 0.07 + 0.03 compares as exactly 0.10.
    return round((a or 0.0) + (b or 0.0), 3)


def parse_location(loc: dict[str, Any]) -> HourlySeries:
    h = loc["hourly"]
    start = datetime.fromisoformat(h["time"][0]).replace(tzinfo=UTC)
    return HourlySeries(
        start=start,
        wind=list(h["wind_speed_10m"]),
        gust=list(h["wind_gusts_10m"]),
        rain=[_sum(r, s) for r, s in zip(h["rain"], h["showers"], strict=True)],
        snow=list(h["snowfall"]),
    )


def parse_response(data: Any) -> list[HourlySeries]:
    """One location returns an object; several return a list in request order."""
    items = data if isinstance(data, list) else [data]
    return [parse_location(x) for x in items]


def forecast_days_needed(until: datetime, now: datetime) -> int:
    days = math.ceil((until - utc_midnight(now)).total_seconds() / 86400) + 1
    for bucket in _DAY_BUCKETS:
        if days <= bucket:
            return bucket
    return MAX_FORECAST_DAYS


def _cache_key(p: LatLon, now: datetime) -> str:
    # Keyed by the current UTC hour: forecasts update at most hourly.
    return f"wx:{p.lat:.4f}:{p.lon:.4f}:{now.astimezone(UTC):%Y%m%d%H}"


class OpenMeteoClient:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        base_url: str = BASE_URL,
        proxy_token: str = "",
        api_key: str = "",
    ) -> None:
        """`base_url` may point at our Cloudflare Worker proxy (sent `proxy_token` as
        X-Proxy-Token) or the paid customer API (`api_key` sent as `apikey`)."""
        self._client = client
        self._sem = asyncio.Semaphore(MAX_CONCURRENT)
        self._url = base_url
        self._headers = {"X-Proxy-Token": proxy_token} if proxy_token else None
        self._api_key = api_key

    async def _fetch_chunk(self, points: Sequence[LatLon], days: int) -> list[HourlySeries]:
        params = {
            "latitude": ",".join(f"{p.lat:.4f}" for p in points),
            "longitude": ",".join(f"{p.lon:.4f}" for p in points),
            "hourly": HOURLY_VARS,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "forecast_days": str(days),
        }
        if self._api_key:
            params["apikey"] = self._api_key
        async with self._sem:
            data = await get_json(
                self._client, self._url, service=SERVICE, params=params, headers=self._headers
            )
        series = parse_response(data)
        if len(series) != len(points):
            raise ValueError(f"Open-Meteo returned {len(series)} locations for {len(points)}")
        return series

    async def series_for(
        self, points: Sequence[LatLon], until: datetime, now: datetime | None = None
    ) -> dict[LatLon, HourlySeries]:
        """Hourly series for each (already snapped) point covering up to `until`."""
        now = now or datetime.now(UTC)
        unique = list(dict.fromkeys(points))
        keys = {p: _cache_key(p, now) for p in unique}
        cached: dict[str, HourlySeries] = await cache.aget_many(list(keys.values()))
        out: dict[LatLon, HourlySeries] = {}
        missing: list[LatLon] = []
        for p in unique:
            s = cached.get(keys[p])
            if s is not None and s.end >= min(until, horizon_end(now)):
                out[p] = s
            else:
                missing.append(p)
        if missing:
            days = forecast_days_needed(until, now)
            chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]
            results = await asyncio.gather(*(self._fetch_chunk(c, days) for c in chunks))
            fresh: dict[str, HourlySeries] = {}
            for chunk, series in zip(chunks, results, strict=True):
                for p, s in zip(chunk, series, strict=True):
                    out[p] = s
                    fresh[keys[p]] = s
            await cache.aset_many(fresh, CACHE_TTL_S)
        log.info(
            "weather: %d points, %d cached, %d fetched in %d requests",
            len(unique),
            len(unique) - len(missing),
            len(missing),
            math.ceil(len(missing) / CHUNK_SIZE),
        )
        return out
