"""Place autocomplete: TomTom Fuzzy Search (primary) with Photon fallback.

TomTom: https://docs.tomtom.com/search-api/documentation/search-service/fuzzy-search
Photon: https://github.com/komoot/photon/blob/master/docs/api-v1.md
TomTom's free tier is 2,500 searches/month, so results are cached for 24 h and any
TomTom failure (including 429) falls through to Photon.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

import httpx
from django.core.cache import cache

from .base import ProviderError
from .http import get_json

log = logging.getLogger(__name__)

TOMTOM_URL = "https://api.tomtom.com/search/2/search/{q}.json"
PHOTON_URL = "https://photon.komoot.io/api/"
LIMIT = 5
CACHE_TTL_S = 24 * 3600
NORTH_AMERICA_BBOX = "-170,14,-50,72"


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    lat: float
    lon: float
    provider: str


def parse_tomtom(data: dict[str, Any]) -> list[Place]:
    out = []
    for r in data.get("results", []):
        addr = r.get("address", {})
        label = addr.get("freeformAddress") or r.get("poi", {}).get("name")
        country = addr.get("countryCode")
        if label and country and country not in label:
            label = f"{label}, {country}"
        pos = r.get("position") or {}
        if label and "lat" in pos and "lon" in pos:
            out.append(Place(label, float(pos["lat"]), float(pos["lon"]), "tomtom"))
    return out


def parse_photon(data: dict[str, Any]) -> list[Place]:
    out = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        parts = [p.get("name"), p.get("city"), p.get("state"), (p.get("countrycode") or "")]
        seen: list[str] = []
        for part in parts:
            if part and part not in seen:
                seen.append(part)
        lon, lat = f["geometry"]["coordinates"]
        if seen:
            out.append(Place(", ".join(seen), float(lat), float(lon), "photon"))
    return out


class Geocoder:
    def __init__(self, client: httpx.AsyncClient, tomtom_key: str) -> None:
        self._client = client
        self._key = tomtom_key

    async def _tomtom(self, q: str) -> list[Place]:
        params = {
            "key": self._key,
            "typeahead": "true",
            "limit": str(LIMIT),
            "countrySet": "US,CA,MX",
            "idxSet": "Geo,PAD,Addr,Str,POI",
        }
        data = await get_json(
            self._client,
            TOMTOM_URL.format(q=quote(q, safe="")),
            service="TomTom search",
            params=params,
            retries=0,
        )
        return parse_tomtom(data)

    async def _photon(self, q: str) -> list[Place]:
        params = {"q": q, "limit": str(LIMIT), "lang": "en", "bbox": NORTH_AMERICA_BBOX}
        data = await get_json(self._client, PHOTON_URL, service="Photon search", params=params)
        return parse_photon(data)

    async def search(self, q: str) -> list[dict[str, Any]]:
        norm = " ".join(q.lower().split())
        key = "geo:" + hashlib.sha1(norm.encode()).hexdigest()
        if (hit := await cache.aget(key)) is not None:
            return hit
        places: list[Place] = []
        if self._key:
            try:
                places = await self._tomtom(norm)
            except ProviderError as exc:
                log.warning("TomTom search failed, falling back to Photon: %s", exc.message)
        if not places:
            places = await self._photon(norm)
        result = [asdict(p) for p in places[:LIMIT]]
        await cache.aset(key, result, CACHE_TTL_S)
        return result
