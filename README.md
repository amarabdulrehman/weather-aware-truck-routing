# Weather-Aware Truck Routing

Plan a truck trip, get **3 routes**, and see which one is safest given the **forecast weather at the time the truck will actually be there** and the **load weight**. A corridor heatmap with a 0–48 h slider shows how the weather moves across the whole region.

- **Live app:** https://weather-aware-truck-routing-utri.onrender.com (Render free tier sleeps when idle: the first request can take ~30 s, and the app tells you so)
- **Loom walkthrough (8:44):** https://www.loom.com/share/d5bcd33aaeb740d588c439042aa6021e (script: [`docs/LOOM_SCRIPT.md`](docs/LOOM_SCRIPT.md))
- Docs: [`docs/DECISIONS.md`](docs/DECISIONS.md) (API verification log and design decisions), [`docs/TIMELOG.md`](docs/TIMELOG.md)

![Buffalo → Cleveland at 42,000 lb, slider at +2 h: the lettered dots are each route's truck at that hour, coloured by the risk where it is; the trip recap and recommended route sit above the three route cards](docs/screenshot.jpg)

**What it does**

1. You enter origin, destination (autocomplete), departure date/time and load (lb or kg), and pick a checkpoint interval of 10, 25 or 50 mi.
2. The backend gets 3 distinct truck routes (TomTom, truck mode with vehicle weight).
3. Along each route it places a checkpoint every N miles, works out **when the truck reaches it**, and fetches the hourly forecast **for that hour** (Open-Meteo).
4. Each checkpoint is classified Low → No Travel from wind, rain, snow and load. The route gets risk miles per level and an average risk.
5. The routes are ranked and one is recommended, with a sentence explaining why.
6. The map shows the 3 routes coloured by risk, checkpoint tooltips (ETA, wind, gusts, rain, snow, level, reasons), and a corridor heatmap you can play or scrub hour by hour (Overall / Wind / Rain / Snow).
7. **Truck position on the slider** (an addition beyond the brief, approved by me): as you scrub or play the 0–48 h slider, a lettered dot shows where each route's truck is at that hour, coloured by the route risk there. You can watch the truck pass a spot before or after the storm the heatmap shows.
8. Once results are up, the form folds into a one-line trip recap with **Edit trip** (Cancel keeps the current results). The recommended route gets its own card with the reason and a **Show on map** button, every route card shows its worst risk level at a glance, and origin and destination can be swapped in one click.

Three one-click examples are built in. Each was picked by scanning the live forecast for a corridor that had interesting weather at the time of writing (Buffalo → Cleveland lake-effect snow, Denver → Salt Lake City mountain wind, Chicago → Minneapolis).

## How it works

```mermaid
flowchart LR
  U[Browser<br/>React + MapLibre] -->|POST /api/plan| P[Django async view]
  P --> V{Validate<br/>DRF serializer}
  V --> R[Routing provider<br/>TomTom → HERE fallback]
  R -->|1-3 routes| A[Add via-point<br/>alternatives until 3 distinct]
  A --> S[Place checkpoints every N mi<br/>ETA from provider travel times]
  S --> W[Open-Meteo hourly forecast<br/>batched 50 pts/request, cached]
  W --> C[Classify each checkpoint<br/>wind + load, rain, snow]
  C --> K[Score routes<br/>risk miles, average risk]
  K --> REC[Rank + explain]
  REC -->|routes, checkpoints, recommendation, plan_id| U
  U -->|POST /api/corridor-forecast plan_id| G[Uniform lattice around routes<br/>≤500 points]
  G --> W2[Open-Meteo 49 hours]
  W2 -->|column-oriented frames| U
  U --> H[Heatmap: 49 frames in memory<br/>slider swaps data, no network]
```

One Docker service: Django (uvicorn, ASGI) serves `/api/*`, and WhiteNoise serves the built React app with pre-compressed, immutable hashed assets.

## Risk logic

**Per checkpoint**, using the forecast hour nearest to the truck's ETA there:

| Level | Wind (sustained, mph) | Rain (in/hr) | Snow (in/hr) |
|---|---|---|---|
| Low | < 25 | < 0.10 | < 0.5 |
| Moderate | 25–34 | 0.10–0.24 | 0.5–0.9 |
| High | 35–44 | 0.25–0.49 | 1.0–1.9 |
| Severe | 45–54 | 0.50–1.00 | 2.0–3.0 |
| No Travel | ≥ 55 | > 1.00 | > 3.0 |

**Load rules** (they only ever raise the level, and only for wind):
- wind 45–54 mph **and** load > 30,000 lb → **No Travel**
- wind 35–44 mph **and** load > 40,000 lb → at least **Severe**

Checkpoint level = **max(wind-with-load, rain, snow)**. Every checkpoint carries the reasons, e.g. `Wind 47 mph with 35,000 lb load (>30,000 lb) → No Travel`.

**Per route**: the stretch between two consecutive checkpoints takes the **worse** of its two ends (the truck has to pass the worse point). That gives miles at each level, which add up to the route length, and a distance-weighted **average risk** on a 0–4 scale.

**Ranking** compares routes key by key and the first difference decides:

1. fewest **No Travel** miles
2. fewest **Severe** miles
3. fewest **High** miles
4. lowest **average risk**
5. shortest **drive time**

Miles within 0.5 mi count as equal, and averages within 0.005 (they are shown to 2 decimals). The explanation names the key that decided, e.g. *"Route B recommended: 0 Severe miles (Route A: 42), and only 1 h longer."* If **every** route has No Travel miles, the app shows **"Not recommended to depart at this time"** and lists where and when.

### Worked example

38,000 lb load, 25-mile checkpoints. Route A, 100 mi, 5 checkpoints:

| Mile | ETA | Wind | Rain | Snow | Wind level (with load) | Rain | Snow | **Checkpoint** |
|---|---|---|---|---|---|---|---|---|
| 0 | 08:00 | 18 | 0.00 | 0.0 | Low | Low | Low | **Low** |
| 25 | 08:25 | 31 | 0.12 | 0.0 | Moderate | Moderate | Low | **Moderate** |
| 50 | 08:50 | 47 | 0.05 | 0.0 | Severe → **No Travel** (load > 30,000) | Low | Low | **No Travel** |
| 75 | 09:15 | 38 | 0.00 | 0.6 | High (load ≤ 40,000, no bump) | Low | Moderate | **High** |
| 100 | 09:40 | 20 | 0.00 | 0.0 | Low | Low | Low | **Low** |

Stretches: 0–25 Moderate, 25–50 No Travel, 50–75 No Travel, 75–100 High. So Route A has **50 No Travel miles**, 25 High, 25 Moderate, and average risk (1·25 + 4·50 + 2·25)/100 = **2.75**. Any route with 0 No Travel miles beats it, however long it is. If all three had No Travel miles, the app would say not to depart.

The same load at 40,500 lb would also turn the 38 mph checkpoint into **Severe** (35–44 mph with load > 40,000 lb).

## Assumptions

The spec left these open. Each choice is deliberate and covered by tests.

- **No Travel first in the ranking.** The spec ranks by Severe miles first; No Travel is worse than Severe, so it is compared before it.
- **Shared table edges go to the higher level** (e.g. rain exactly 0.25 in/hr is High). Outer edges are taken literally: wind ≥ 55 is No Travel; rain > 1.00 and snow > 3.0 are strict. Load rules use strict `>` as written ("> 30,000 lb").
- **Wind means sustained 10 m wind.** Gusts are shown in tooltips but don't change the level, because the rules say "wind".
- **Rain intensity = Open-Meteo `rain + showers`** (liquid, preceding-hour sum). `precipitation` would double-count snow. Snow intensity = `snowfall`, requested in inches.
- **Forecast hour = the hour nearest to the ETA.** Open-Meteo values are preceding-hour sums, so this is the closest match to "conditions when the truck is there".
- **ETA** comes from the provider's own per-point travel times (TomTom `progress[]`), interpolated between them. It falls back to proportional-by-distance only when a provider gives none. Every route reports which method was used. Haversine miles along the polyline are scaled to the provider's distance, so checkpoints line up with the provider's mileage.
- **Departure** must be within the forecast horizon (Open-Meteo ≈ 16 days). Times up to 5 minutes in the past are accepted so "now" isn't rejected by clock drift.
- **Three routes.** If the provider returns fewer than 3 distinct routes, extra ones are requested through via-points offset 15% then 30% of the trip length to each side. A candidate that shares > 85% of its length with an existing route is a duplicate. If fewer than 3 distinct routes exist, the app says so rather than showing near-copies.
- **Corridor heatmap** samples a uniform lattice (12 mi cells, ±30 mi around the routes, ≤ 500 points) rather than perpendicular offsets, and the kernel is calibrated so **colour = risk level, not point density**. Low gets a faint weight so calm areas read as "checked, calm" and not "no data". Hours beyond the forecast horizon are left blank and the slider label says so. Heatmap levels use the same rules and the same load.
- **Weight** is entered in lb or kg and sent to the routing provider in kg. The maximum accepted is 120,000 lb.
- **Server**: a single uvicorn process (ASGI) rather than gunicorn with uvicorn workers. The plan cache is in-process, so a second worker couldn't see plans made by the first. Async views keep one process busy with I/O instead of blocking.
- **Mobile**: the map sits on top with the heatmap controls in a strip under it (so they never cover the route), and the form and results scroll below.
- **Without a TomTom key** (local development only), the backend uses the public OSRM demo as a clearly labelled `osrm-dev` mock. It is a car profile with no weight support, so it is never used in production.

## APIs and why

| Need | Choice | Why |
|---|---|---|
| Truck routing | **TomTom Calculate Route** (truck mode, `vehicleWeight`, `maxAlternatives`, `departAt`) | Truck profile with weight on a free tier (20k requests/month). `progress[]` gives travel time per point for accurate ETAs. |
| Routing fallback | **HERE Routing v8** (optional, `HERE_API_KEY`) | Truck mode with `vehicle[grossWeight]`. Used automatically if TomTom fails. |
| Weather | **Open-Meteo** forecast | No key, hourly wind/gust/rain/showers/snowfall for 16 days, many points per request. |
| Geocoding | **TomTom Search** with **Photon** fallback | TomTom's free search quota is small (2.5k/month), so results are cached for 24 h and Photon takes over automatically on errors or 429. Nominatim forbids autocomplete. |
| Basemap | **OpenFreeMap** positron | No key. The light style keeps risk colours readable and is much cheaper to render than richer styles (see Performance). |

Rejected: the public OpenRouteService API caps alternative routes at 100 km. Details, doc links and real-call evidence for every API are in [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Performance notes

Measured locally on an Apple-silicon Mac, Chrome, production build served by Django/WhiteNoise.

- **Heatmap slider:** with the heatmap **and** the 3 moving trucks updating, advancing one hour every frame measured **60 fps** (p95 17.6 ms, worst frame 17.8 ms). Truck positions are computed from precomputed tracks (binary search, no allocation-heavy work) inside the same rAF callback as the heatmap. Before the trucks were added: advancing **one hour every frame** (a stress test well beyond the 4 fps playback) measured **59.3 fps** warm (p50 16.7 ms, p95 17.3 ms, p99 17.6 ms) and **56 fps** on the very first pass. Scrubbing makes **zero** network requests. How:
  - all 49 hours arrive in **one** request as column-oriented arrays;
  - per-hour GeoJSON is built once and memoised, and every frame is pre-built in `requestIdleCallback` right after the data arrives;
  - the slider writes to a tiny external store; the map subscribes **outside React** and calls `source.setData()` at most once per animation frame, so React re-renders only the hour label.
- **Lighthouse (desktop, production build):** Performance **100**, Accessibility **100**, Best Practices **100**, SEO **100** (FCP 0.4 s, LCP 0.4 s, TBT 0 ms, CLS 0). Switching the basemap from `liberty` to `positron` took TBT from 980 ms to 0 ms.
- **Bundle:** initial JS **67 KB gzipped**. MapLibre (284 KB gzipped) is a lazy chunk loaded after the panel renders, and is not preloaded.
- **API (TomTom truck routing, local):** Denver → Salt Lake City plan ≈ 4.5 s cold (TomTom routing 3.6 s for 3 truck routes, weather 0.8 s); Buffalo → Cleveland ≈ 3.3 s. Corridor forecast ≈ 0.8 s. Repeat requests hit the cache. Every response includes `timings_ms`.
- **Upstream load:** weather is fetched in 50-point chunks (6 in parallel), cached per 0.05° cell and UTC hour for 30 min. Geocoding is debounced (250 ms, ≥ 3 chars) and cached for 24 h.

## Run locally

Requirements: Python 3.12, Node 22.

```bash
cp .env.example .env    # then paste your TomTom key after TOMTOM_API_KEY=
```

Backend (http://127.0.0.1:8000):

```bash
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
cd backend && .venv/bin/uvicorn config.asgi:application --reload --port 8000
```

Frontend (http://localhost:5173, proxies `/api` to the backend):

```bash
cd frontend && npm ci && npm run dev
```

Without `TOMTOM_API_KEY` the backend falls back to the `osrm-dev` mock so everything still runs.

Checks (the same ones CI runs):

```bash
cd backend && .venv/bin/ruff check . && .venv/bin/black --check . && .venv/bin/mypy . && .venv/bin/pytest --cov
```

```bash
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Backend coverage is 99% (routing_core 99%). Production image: `docker build -t truck-routing . && docker run -p 8000:8000 -e TOMTOM_API_KEY=... truck-routing`.

**Deploy (Render):** New → Blueprint → pick this repo (`render.yaml`), then set `TOMTOM_API_KEY` (and optionally `HERE_API_KEY`) in the dashboard. `DJANGO_SECRET_KEY` is generated. Health check: `/api/health`.

**Weather proxy (recommended on Render).** Open-Meteo rate-limits its free API per IP, and its terms warn that hosts like Render "might be rate-limited earlier" because outbound IPs are shared. In the final check the live app got HTTP 429 from Open-Meteo while the same request worked from a home connection. Open-Meteo applies limits per Cloudflare account for requests from Workers, so weather can go through a tiny Worker instead:

1. `cd deploy/openmeteo-proxy && npx wrangler login && npx wrangler deploy` (or paste `worker.js` into a new Worker in the Cloudflare dashboard).
2. `npx wrangler secret put PROXY_TOKEN` with any long random string (or the dashboard's Settings → Variables and Secrets).
3. On Render, set `OPEN_METEO_URL=https://<your-worker>.workers.dev/v1/forecast` and `OPEN_METEO_PROXY_TOKEN` to the same string, then redeploy.

The Worker only forwards `GET /v1/forecast` with the secret header, so it isn't an open proxy. With these unset, the backend calls Open-Meteo directly.

## Limitations and next steps

- **Forecast resolution:** hourly, ~1–11 km model grid. Mountain passes and lake-effect bands can be narrower than that.
- **Nearest-hour lookup** rather than interpolating between hours.
- **Truck restrictions** (bridge heights, hazmat, length) aren't modelled; only weight is sent.
- **Open-Meteo free quota** is about 600 location-calls a minute, and one corridor heatmap uses about 400. Planning several trips within the same minute can briefly return "rate limit reached"; waiting a minute fixes it. A paid key (`OPEN_METEO_API_KEY`) removes the limit.
- **Plan cache is in-process** (LocMem), hence one worker. Point `CACHE_BACKEND` at Redis to scale out.
- **Free tiers:** TomTom search (2.5k/month) and Open-Meteo (non-commercial) are fine for a demo, not for production traffic.
- Next steps: departure-time sweep ("leave 3 h later and avoid the storm"), road-surface/ice risk from temperature, live traffic incidents, and email/SMS alerts when a planned route's risk changes.
