# Time log (budget: 16 h hard cap, 15 h planned)

"Landed" is the commit time (local), a fact from `git log`. **Actual hours: to be confirmed by Amar before submitting.**

| Phase | Work | Target | Landed | Actual | Notes |
|---|---|---|---|---|---|
| 0 | API verification, fixtures, DECISIONS.md | 1.0 h | Dec 6 01:36 / 01:39 | | Open-Meteo verified end to end (snowfall unit, list vs object shape). TomTom real calls made later the same night once the key existed (found a via-request bug). HERE docs 403 to automated fetches, read in a browser / OpenAPI spec. |
| 1 | routing_core: risk, sampling, scoring, ranking + tests | 3.0 h | 01:51 | | Boundary and load-rule edge cases written as tests first. |
| 2 | Providers + /api/plan + /api/corridor-forecast | 2.5 h | 01:59 | | OSRM dev mock added so everything runs without keys. |
| 3 | Frontend form, map, routes, cards | 3.0 h | 02:11 | | |
| 4 | Heatmap + slider + play | 2.5 h | 02:11 | | Rebuilt the corridor sampler as a calibrated lattice after the first version showed density, not risk. 59 fps measured. |
| 5 | Polish, errors, mobile, examples, perf | 1.5 h | 02:18 | | Lighthouse 60 → 100 (basemap switch), contrast fixes. |
| 6 | CI, Docker, Render, README, Loom script | 1.5 h | Dec 6 | | Deployed on Render (Docker, free plan); live smoke test passed with TomTom routing. Final check found Open-Meteo 429s on Render's shared IP, so added an optional Cloudflare Worker weather proxy. |
| **Total** | | **15 h** | | | |
