# Decisions & API verification log

Every external API was checked against its official docs before any client code was written. Each entry gives the doc URL, the date checked, what was verified, and the evidence. **Status** is ✅ when verified by docs plus a real call, 📄 when docs only (a real call is still pending), and ⛔ when not verified yet.

---

## 1. Open-Meteo Forecast API ✅

- Docs: https://open-meteo.com/en/docs · Terms: https://open-meteo.com/en/terms · Pricing: https://open-meteo.com/en/pricing (checked 2026-12-06)
- Endpoint: `GET https://api.open-meteo.com/v1/forecast`
- Request used: `hourly=wind_speed_10m,wind_gusts_10m,rain,showers,snowfall,precipitation&wind_speed_unit=mph&precipitation_unit=inch&timezone=GMT&forecast_days=N`

| Fact | Source | Evidence |
|---|---|---|
| `rain`, `showers`, `snowfall`, `precipitation` are **preceding-hour sums** | Docs table, "Valid time" column | The value at 14:00 is the amount from 13:00 to 14:00. This matches "in/hr" in the risk table. |
| `wind_speed_10m` is an **instantaneous** value; `wind_gusts_10m` is the **max of the preceding hour** | Docs table | We use sustained wind for risk; gusts are shown for information only. |
| `snowfall` defaults to **cm** | Docs table: unit "cm (inch)" | — |
| `precipitation_unit=inch` **also converts snowfall to inches** | The docs only imply this, so it was **verified with a real call** | We requested the same 4 mountain points twice. cm / inch = **2.54** for every snowy hour (e.g. 1.26 cm vs 0.496 in), and `hourly_units.snowfall = "inch"`. **No manual conversion needed.** |
| `wind_speed_unit=mph` works | Real call | `hourly_units.wind_speed_10m = "mp/h"`; km/h / mph = 1.61 |
| Multiple coordinates: comma-separated `latitude=`/`longitude=` lists | Docs | A real call with 3 points returned a **JSON list** of location objects in request order. A single point returns an **object**, not a list, so the client must handle both shapes. |
| No documented maximum number of locations per request | Docs | We chunk at **50 points per request** and run the chunks concurrently, which keeps the URLs short. |
| `forecast_days` is 0–16, default 7 | Docs | The forecast horizon is ~16 days from today (00:00 UTC). |
| Returned lat/lon is the **grid-cell centre**, not the requested point | Docs + real call (39.74 → 39.7469) | We map results back to request points by **index order**, not by coordinates. |
| Free tier: <10,000 calls/day, 5,000/hour, 600/min, **non-commercial only** | Terms / pricing | This take-home qualifies as non-commercial. The docs don't say how a multi-location request is counted, so we keep the request count low with caching and chunking. |
| `models` default is `best_match` (ICON/GFS/IFS plus regional models, 1–11 km) | Docs | Rounding coordinates to 0.05° (~5 km) is close to the model grid. |

Fixtures: `backend/tests/fixtures/openmeteo_multi.json` (a list of 2 locations, 24 h) and `openmeteo_single.json` (an object, 24 h).

**Decisions**
- Rain intensity (in/hr) = `rain + showers` (liquid only). `precipitation` also includes snow water-equivalent, so using it would double-count snow.
- Snow intensity (in/hr) = `snowfall`, which is already in inches.
- Wind = `wind_speed_10m` (sustained). Gusts don't change the level, because the rules say "wind", not "gusts".

---

## 2. TomTom Routing API, Calculate Route 📄 (real call pending: needs `TOMTOM_API_KEY`)

- Docs: https://docs.tomtom.com/routing-api/documentation/tomtom-maps/calculate-route (redirected from developer.tomtom.com; checked 2026-12-06)
- `GET https://api.tomtom.com/routing/1/calculateRoute/{lat,lon:lat,lon[:via...]}/json?key=...`

| Param | Verified |
|---|---|
| `travelMode=truck` | Supported and **not** marked beta (unlike bus/van/taxi) |
| `vehicleWeight` | Integer, **kilograms**, default 0. Only applies when non-zero and no consumption model is set. We convert lb → kg with `round(lb × 0.45359237)`. |
| `vehicleCommercial=true` | Boolean, default false |
| `maxAlternatives` | 0–5; "fewer may be returned". We request 2, for 3 routes total. |
| `alternativeType=anyRoute` | The default. `betterRoute` and `minDeviation*` are only for route reconstruction, so they aren't needed. |
| `departAt` | RFC 3339, e.g. `2026-12-07T08:00:00-07:00`. If the offset is omitted, the origin's local time is assumed, **so we always send an explicit UTC offset.** |
| `routeRepresentation=polyline` | The default. Points come in `routes[].legs[].points[] {latitude, longitude}`. |
| `computeTravelTimeFor=all` | Adds `noTrafficTravelTimeInSeconds`, `historicTrafficTravelTimeInSeconds` and `liveTrafficIncidentsTravelTimeInSeconds` |
| `extendedRouteRepresentation=travelTime` (and `distance`) | Adds `routes[].progress[] {pointIndex, distanceInMeters, travelTimeInSeconds}`. **Not one entry per point**: the first and last points are always included, and values in between can be interpolated. |
| Via points | Extra `lat,lon` items in the path. Each adds a leg, max 150. A `circle(lat,lon,radius)` waypoint adds no leg. |
| Response summary | `lengthInMeters`, `travelTimeInSeconds`, `trafficDelayInSeconds`, `departureTime`, `arrivalTime` |

- **Free tier** (https://docs.tomtom.com/pricing): **20,000 Routing requests per month**, no card. The pricing page doesn't say whether truck parameters are restricted on the free tier, and the routing doc lists no tier restriction. **This gets confirmed by a real call with `travelMode=truck&vehicleWeight=…`** (pending).

**ETA method (decision):** use TomTom's `progress[]` (`travelTimeInSeconds` at known `pointIndex` values). The ETA of a checkpoint is interpolated linearly by distance between the two progress entries on either side of it. This captures speed differences along the route (mountain grades vs interstate) better than whole-route proportional interpolation. If `progress` is missing (for example from the HERE provider), we fall back to `eta = depart + total_time × cum_miles / total_miles`. The method used is recorded on every route in the API response.

---

## 3. TomTom Search API, Fuzzy Search 📄 (real call pending)

- Docs: https://docs.tomtom.com/search-api/documentation/search-service/fuzzy-search (service v2, page last edited 2026-01-30)
- `GET https://api.tomtom.com/search/2/search/{url-encoded query}.json?key=...&typeahead=true&limit=5&countrySet=US,CA&idxSet=Geo,PAD,Addr,Str`
- Response: `results[].address.freeformAddress`, `results[].position {lat, lon}`, `results[].type`
- The page notes that TomTom now recommends the Places Search API for new integrations. Fuzzy Search is still documented and supported.
- ⚠️ **Free tier is only 2,500 Search requests per month** (Places "Suggest" is 10K/month). With keystroke autocomplete, a few reviewers could use that up. Mitigations: 250 ms debounce, a 3-character minimum, server-side caching of queries, and **automatic fallback to Photon** when TomTom fails or returns 429.
- **Decision (2026-12-06, confirmed by Amar):** TomTom Fuzzy Search is primary and Photon is the automatic fallback. Queries are cached server-side by normalised text for 24 h, the frontend only searches from 3 characters with a 250 ms debounce, and every suggestion records which provider returned it.

---

## 4. Photon (komoot) geocoder fallback 📄

- Docs: https://photon.komoot.io, https://github.com/komoot/photon/blob/master/docs/api-v1.md
- `GET https://photon.komoot.io/api/?q=...&limit=5&lang=en&layer=city&layer=street&...`, plus `bbox=minLon,minLat,maxLon,maxLat` to restrict results to North America
- Response: a GeoJSON FeatureCollection. `geometry.coordinates = [lon, lat]`. `properties` includes `name`, `city`, `state`, `country`, `countrycode`, `osm_key`, `osm_value`.
- Usage policy: fair use; heavy use gets throttled or banned, with no availability guarantee. That's acceptable for a fallback, and we cache results on our side.

## 5. HERE Routing API v8 ⛔ (not verified yet)

- The doc pages (https://www.here.com/docs/bundle/routing-api-developer-guide-v8/…) return **HTTP 403 to automated fetches**. They will be verified in a browser before the HERE adapter is written (Phase 2). HERE is optional backup only. Nothing about HERE is taken from memory.

## 6. OpenFreeMap tiles ✅

- `https://tiles.openfreemap.org/styles/liberty` → HTTP 200, `application/json` (a MapLibre style). No key needed.

## 7. Rejected options

- **Public OpenRouteService API**: alternative routes are capped at **100 km** ("Distance (alternative & round trip)", https://giscience.github.io/openrouteservice/hosted-api-restrictions), which is useless for long-haul trucking.
- **Nominatim for autocomplete**: listed under "Unacceptable Use" in the OSMF policy (https://operations.osmfoundation.org/policies/nominatim/), which says autocomplete must not be built on the API.
