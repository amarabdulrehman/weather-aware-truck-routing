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

## 2. TomTom Routing API, Calculate Route ✅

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

- **Free tier** (https://docs.tomtom.com/pricing): **20,000 Routing requests per month**, no card.
- **Real calls (2026-12-06, Freemium "Evaluation" key from my.tomtom.com):**
  - Truck parameters work on the free tier: Denver → Salt Lake City with `travelMode=truck&vehicleWeight=16329&maxAlternatives=2` returned **3 routes** (860 / 846 / 788 km), each with `progress[]` (85–168 entries, first `{pointIndex: 0, travelTimeInSeconds: 0}`, last on the final point at exactly `summary.travelTimeInSeconds`).
  - With a via point the response has one leg per stop (1371 + 899 points), and **`progress[].pointIndex` counts across the concatenated legs** (last index 2269 = 2270 points − 1). Our parser joins legs the same way.
  - **Bug found by the real call:** a via request with `maxAlternatives=0` **and** `alternativeType=anyRoute` returns `400 BAD_INPUT: "maxAlternative must be greater than 0 when alternativeType is set"`. `alternativeType` is now only sent when alternatives > 0, with a regression test.
  - The new MyTomTom dashboard's sample uses the **Orbis** endpoint (`/maps/orbis/routing/calculateRoute/...&apiVersion=2`). The documented `/routing/1/calculateRoute` endpoint used here works with the same key, so we stay on the one we verified.
  - Fixtures (real, `sections` dropped): `tomtom_route_denver_cosprings.json` (2 routes), `tomtom_route_via.json` (1 route, 2 legs).

**ETA method (decision):** use TomTom's `progress[]` (`travelTimeInSeconds` at known `pointIndex` values). The ETA of a checkpoint is interpolated linearly by distance between the two progress entries on either side of it. This captures speed differences along the route (mountain grades vs interstate) better than whole-route proportional interpolation. If `progress` is missing (for example from the HERE provider), we fall back to `eta = depart + total_time × cum_miles / total_miles`. The method used is recorded on every route in the API response.

---

## 3. TomTom Search API, Fuzzy Search ✅

- Docs: https://docs.tomtom.com/search-api/documentation/search-service/fuzzy-search (service v2, page last edited 2026-01-30)
- `GET https://api.tomtom.com/search/2/search/{url-encoded query}.json?key=...&typeahead=true&limit=5&countrySet=US,CA,MX&idxSet=Geo,PAD,Addr,Str,POI`
- Response: `results[].address.freeformAddress`, `results[].position {lat, lon}`, `results[].type`
- **Real call (2026-12-06):** `salt lake` with the parameters above returned Salt Lake City, South/North Salt Lake (type `Geography`) and POIs, including one in Canada, which is why the label gets a country code. Fixture: `tomtom_search_salt_lake.json`.
- The page notes that TomTom now recommends the Places Search API for new integrations. Fuzzy Search is still documented and supported.
- ⚠️ **Free tier is only 2,500 Search requests per month** (Places "Suggest" is 10K/month). With keystroke autocomplete, a few reviewers could use that up. Mitigations: 250 ms debounce, a 3-character minimum, server-side caching of queries, and **automatic fallback to Photon** when TomTom fails or returns 429.
- **Decision (2026-12-06, confirmed by Amar):** TomTom Fuzzy Search is primary and Photon is the automatic fallback. Queries are cached server-side by normalised text for 24 h, the frontend only searches from 3 characters with a 250 ms debounce, and every suggestion records which provider returned it.

---

## 4. Photon (komoot) geocoder fallback ✅ (real call: `photon_salt_lake.json`)

- Docs: https://photon.komoot.io, https://github.com/komoot/photon/blob/master/docs/api-v1.md
- `GET https://photon.komoot.io/api/?q=...&limit=5&lang=en&layer=city&layer=street&...`, plus `bbox=minLon,minLat,maxLon,maxLat` to restrict results to North America
- Response: a GeoJSON FeatureCollection. `geometry.coordinates = [lon, lat]`. `properties` includes `name`, `city`, `state`, `country`, `countrycode`, `osm_key`, `osm_value`.
- Usage policy: fair use; heavy use gets throttled or banned, with no availability guarantee. That's acceptable for a fallback, and we cache results on our side.

## 5. HERE Routing API v8 📄 (optional fallback; no key, so no real call)

- The HTML guide returns HTTP 403 to automated fetches, so it was read in a browser, and the machine-readable spec was downloaded and parsed: **OpenAPI spec v8.166.1**, https://docs.here.com/routing/openapi/router-v8-openapi.yml (checked 2026-12-06).
- `GET https://router.hereapi.com/v8/routes?apiKey=…&transportMode=truck&origin=lat,lon&destination=lat,lon&departureTime=<RFC 3339>&alternatives=N&return=polyline,summary&vehicle[grossWeight]=<kg>[&via=lat,lon]`

| Fact (from the spec) | Use |
|---|---|
| `vehicle[grossWeight]` is an **integer in kg**; the old `truck[...]` group is marked **deprecated** | We send `vehicle[grossWeight]=round(lb × 0.45359237)` |
| `apiKey` is a query parameter | Read from `HERE_API_KEY`, never logged |
| `sections[].summary.duration` is seconds, `summary.length` is metres | Summed across sections (one section per via leg) |
| `sections[].polyline` is a **flexible polyline** | Decoded with `flexpolyline==0.1.0` |
| `alternatives` returns up to N extra routes | Same 3-route strategy as TomTom |

- HERE does not return per-point travel times with this request, so section boundaries give exact cumulative times at via stops, and checkpoints in between use proportional interpolation. Tests use a synthetic fixture built from the spec schema (`here_route_synthetic.json`), clearly named as synthetic.

## 6. OpenFreeMap tiles ✅

- `https://tiles.openfreemap.org/styles/positron` → HTTP 200, a MapLibre style. No key, no usage limit for fair use.
- **Basemap choice: `positron`, not `liberty`.** Lighthouse (desktop) on the production build scored Performance 60 with `liberty`: 980 ms Total Blocking Time, all inside MapLibre laying out liberty's many POI/label/3D layers. With `positron` the same build scores **100** (TBT 0 ms). Its grey palette also lets the risk colours stand out.

## 7. Rejected options

- **Public OpenRouteService API**: alternative routes are capped at **100 km** ("Distance (alternative & round trip)", https://giscience.github.io/openrouteservice/hosted-api-restrictions), which is useless for long-haul trucking.
- **Nominatim for autocomplete**: listed under "Unacceptable Use" in the OSMF policy (https://operations.osmfoundation.org/policies/nominatim/), which says autocomplete must not be built on the API.

## 8. OSRM public demo: dev-mode mock only ✅

- `https://router.project-osrm.org/route/v1/driving/...` (http://project-osrm.org/docs/v5.24.0/api/). Real call saved as `osrm_denver_cosprings.json`.
- It is a **car** profile with no truck or weight support and a demo-only usage policy, so it is **never** a production provider. It is used only when no TomTom/HERE key is configured (`ROUTING_PROVIDER=osrm`), so the app can be developed and tested end to end without keys. Routes it produces are labelled `osrm-dev` in the API and the UI.
- OSRM's per-segment `annotation.duration` values don't sum to the route `duration` (turn penalties are added separately), so they are scaled to the route total before being used as progress points.

## 9. Corridor heatmap: lattice + calibrated kernel

- **Problem found while testing:** sampling the corridor with perpendicular offsets from each route put points much closer together where the 3 routes overlap. MapLibre's heatmap **adds up** overlapping kernels, so a calm area where routes overlapped turned orange/red. The colour showed point density, not risk.
- **Fix:** sample a **uniform lattice** (12 mi cells, inside a ±30 mi band around any route, capped at 500 points by growing the cell ×1.15 until it fits). Then calibrate the kernel so that colour equals risk:
  - MapLibre's kernel is `w · I · 0.3989 · exp(−4.5 (d/r)²)`. Summed over a lattice with spacing `s` this is ≈ `w · I · 0.2785 · (r/s)²`.
  - With `r = 2s` and `I = 0.9` the density ≈ `w`. Weight = level / 4, so Severe (3) → 0.75, No Travel → 1.0. **Low gets 0.12** so checked, calm areas read as faint green and not as "no data".
  - `r` is kept at 2 × cell at every zoom with an exponential `heatmap-radius` expression derived from `cell_miles` and `mid_lat` (pixels per mile = 512 · 2^z / (24901.46 · cos φ)).
  - A unit test sums the kernel numerically over a lattice and checks the density is 1 ± 0.05.
- From zoom 6.5 the heatmap fades into one circle per lattice point (with a tooltip), so the exact value is always inspectable.

## 10. Backend shape

- **Django 5.2 async views** with DRF **serializers for validation only** (DRF `APIView` is sync). One request fans out to routing plus 3 × weather chunks concurrently with `httpx.AsyncClient`. Retries: 2, backoff 0.4 s × 2ⁿ, on timeouts, 429 and 5xx only.
- Cache: Django cache API (LocMem by default; set `CACHE_BACKEND`/`CACHE_LOCATION` for Redis). Weather is cached per 0.05° cell and UTC hour for 30 min, geocoding for 24 h, a plan's routes for 1 h so `/api/corridor-forecast` doesn't re-route. Because LocMem is per process, the container runs **one** uvicorn worker.

