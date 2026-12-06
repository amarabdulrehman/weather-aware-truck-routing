"""Adapters and clients against saved fixtures. No real network: respx intercepts httpx."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx

from providers import geocode, routing_here, routing_osrm, routing_tomtom, weather_openmeteo
from providers.base import NoRouteFound, ProviderError, ProviderTimeout, lb_to_kg
from providers.http import UpstreamClientError, get_json
from providers.weather_openmeteo import (
    HourlySeries,
    OpenMeteoClient,
    forecast_days_needed,
    horizon_end,
    nearest_hour,
    parse_response,
)
from routing_core.models import LatLon

from .conftest import load

DEPART = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
ORIGIN, DEST = LatLon(39.7392, -104.9903), LatLon(40.0, -105.5)


# ---------------------------------------------------------------- http


class TestHttp:
    @respx.mock
    async def test_retries_then_succeeds(self):
        route = respx.get("https://x.test/a").mock(
            side_effect=[httpx.Response(503), httpx.Response(200, json={"ok": 1})]
        )
        async with httpx.AsyncClient() as c:
            assert await get_json(c, "https://x.test/a", service="X") == {"ok": 1}
        assert route.call_count == 2

    @respx.mock
    async def test_timeout_becomes_friendly_error(self):
        respx.get("https://x.test/a").mock(side_effect=httpx.ReadTimeout("slow"))
        async with httpx.AsyncClient() as c:
            with pytest.raises(ProviderTimeout) as exc:
                await get_json(c, "https://x.test/a", service="X")
        assert exc.value.status == 504 and "took too long" in exc.value.message

    @respx.mock
    async def test_rate_limit_message(self):
        respx.get("https://x.test/a").mock(return_value=httpx.Response(429))
        async with httpx.AsyncClient() as c:
            with pytest.raises(ProviderError, match="rate limit"):
                await get_json(c, "https://x.test/a", service="X")

    @respx.mock
    async def test_connection_error(self):
        respx.get("https://x.test/a").mock(side_effect=httpx.ConnectError("down"))
        async with httpx.AsyncClient() as c:
            with pytest.raises(ProviderError, match="unavailable"):
                await get_json(c, "https://x.test/a", service="X")

    @respx.mock
    async def test_4xx_not_retried(self):
        route = respx.get("https://x.test/a").mock(
            return_value=httpx.Response(400, json={"error": "bad"})
        )
        async with httpx.AsyncClient() as c:
            with pytest.raises(UpstreamClientError) as exc:
                await get_json(c, "https://x.test/a", service="X")
        assert route.call_count == 1 and exc.value.body == {"error": "bad"}

    def test_lb_to_kg(self):
        assert lb_to_kg(80_000) == 36_287


# ---------------------------------------------------------------- weather


class TestOpenMeteoParsing:
    def test_multi_location_is_list_and_units(self):
        series = parse_response(load("openmeteo_multi.json"))
        assert len(series) == 2
        s = series[0]
        assert s.start.tzinfo is UTC and s.start.hour == 0
        assert len(s.wind) == len(s.rain) == len(s.snow) == 24

    def test_single_location_is_object(self):
        assert len(parse_response(load("openmeteo_single.json"))) == 1

    def test_rain_is_rain_plus_showers_rounded(self):
        loc = load("openmeteo_single.json")
        h = loc["hourly"]
        h["rain"][0], h["showers"][0] = 0.07, 0.03
        h["rain"][1], h["showers"][1] = None, None
        s = parse_response(loc)[0]
        assert s.rain[0] == 0.1  # exactly on the Moderate boundary, no float noise
        assert s.rain[1] is None

    def test_sample_nearest_hour(self):
        start = datetime(2026, 12, 7, tzinfo=UTC)
        s = HourlySeries(
            start, [1.0, 2.0, 3.0], [5.0, None, 7.0], [0.0, 0.2, 0.0], [0.0, 0.0, None]
        )
        assert s.at(start + timedelta(minutes=29)).wind_mph == 1.0
        b = s.at(start + timedelta(minutes=30))
        assert b.wind_mph == 2.0 and b.gust_mph == 2.0  # missing gust falls back to wind
        assert s.at(start + timedelta(hours=2)) is None  # snow missing
        assert s.at(start - timedelta(hours=2)) is None
        assert s.at(start + timedelta(hours=9)) is None
        assert s.end == start + timedelta(hours=2)

    def test_nearest_hour(self):
        t = datetime(2026, 12, 7, 13, 40, tzinfo=UTC)
        assert nearest_hour(t).hour == 14
        assert nearest_hour(t.replace(minute=20)).hour == 13

    def test_horizon_and_days(self):
        now = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
        assert horizon_end(now) == datetime(2026, 12, 21, 23, 0, tzinfo=UTC)
        assert forecast_days_needed(now + timedelta(hours=10), now) == 3
        assert forecast_days_needed(now + timedelta(days=4), now) == 7
        assert forecast_days_needed(now + timedelta(days=12), now) == 16
        assert forecast_days_needed(now + timedelta(days=30), now) == 16


def _om_payload(n: int, hours: int = 72) -> list[dict]:
    times = [f"2026-12-06T{h % 24:02d}:00" for h in range(hours)]
    loc = {
        "hourly": {
            "time": times,
            "wind_speed_10m": [10.0] * hours,
            "wind_gusts_10m": [20.0] * hours,
            "rain": [0.0] * hours,
            "showers": [0.0] * hours,
            "snowfall": [0.0] * hours,
            "precipitation": [0.0] * hours,
        }
    }
    return [loc] * n


class TestOpenMeteoClient:
    @respx.mock
    async def test_chunks_params_and_cache(self, monkeypatch):
        monkeypatch.setattr(weather_openmeteo, "CHUNK_SIZE", 2)
        now = datetime(2026, 12, 6, 1, 0, tzinfo=UTC)
        calls = []

        def handler(request: httpx.Request):
            q = parse_qs(urlparse(str(request.url)).query)
            calls.append(q)
            n = len(q["latitude"][0].split(","))
            return httpx.Response(200, json=_om_payload(n) if n > 1 else _om_payload(1)[0])

        respx.get(weather_openmeteo.BASE_URL).mock(side_effect=handler)
        pts = [LatLon(40, -100), LatLon(40.05, -100), LatLon(40.1, -100), LatLon(40, -100)]
        async with httpx.AsyncClient() as c:
            client = OpenMeteoClient(c)
            out = await client.series_for(pts, now + timedelta(hours=30), now=now)
            assert len(out) == 3 and len(calls) == 2  # 3 unique points, chunks of 2 → 2 requests
            q = calls[0]
            assert q["wind_speed_unit"] == ["mph"] and q["precipitation_unit"] == ["inch"]
            assert q["timezone"] == ["GMT"] and q["forecast_days"] == ["3"]
            assert "rain" in q["hourly"][0] and "showers" in q["hourly"][0]
            await client.series_for(pts, now + timedelta(hours=30), now=now)
            assert len(calls) == 2  # all cached

    @respx.mock
    async def test_public_api_sends_no_token_or_key(self):
        route = respx.get(weather_openmeteo.BASE_URL).mock(
            return_value=httpx.Response(200, json=_om_payload(1)[0])
        )
        now = datetime(2026, 12, 6, tzinfo=UTC)
        async with httpx.AsyncClient() as c:
            await OpenMeteoClient(c).series_for([LatLon(5, 5)], now + timedelta(hours=2), now=now)
        req = route.calls.last.request
        assert "x-proxy-token" not in req.headers and "apikey" not in str(req.url)

    @respx.mock
    async def test_proxy_url_token_and_api_key(self):
        proxy = "https://wx-proxy.example.workers.dev/v1/forecast"
        route = respx.get(proxy).mock(return_value=httpx.Response(200, json=_om_payload(1)[0]))
        now = datetime(2026, 12, 6, tzinfo=UTC)
        async with httpx.AsyncClient() as c:
            client = OpenMeteoClient(c, base_url=proxy, proxy_token="t0k", api_key="k3y")
            await client.series_for([LatLon(6, 6)], now + timedelta(hours=2), now=now)
        req = route.calls.last.request
        assert req.headers["x-proxy-token"] == "t0k"
        assert parse_qs(urlparse(str(req.url)).query)["apikey"] == ["k3y"]

    @respx.mock
    async def test_location_count_mismatch_raises(self):
        respx.get(weather_openmeteo.BASE_URL).mock(
            return_value=httpx.Response(200, json=_om_payload(1))
        )
        now = datetime(2026, 12, 6, tzinfo=UTC)
        async with httpx.AsyncClient() as c:
            with pytest.raises(ValueError):
                await OpenMeteoClient(c).series_for(
                    [LatLon(1, 1), LatLon(2, 2)], now + timedelta(hours=2), now=now
                )


# ---------------------------------------------------------------- routing


class TestTomTom:
    def test_params(self):
        p = dict(routing_tomtom.build_params("K", DEPART, 80_000, 2))
        assert p["travelMode"] == "truck" and p["vehicleWeight"] == "36287"
        assert p["vehicleCommercial"] == "true" and p["maxAlternatives"] == "2"
        assert p["departAt"] == "2026-12-07T15:00:00+00:00"
        assert p["extendedRouteRepresentation"] == "travelTime"
        assert p["alternativeType"] == "anyRoute"

    def test_params_without_alternatives_omit_alternative_type(self):
        # Real TomTom response: 400 "maxAlternative must be greater than 0 when
        # alternativeType is set". Via-point requests ask for 0 alternatives.
        p = dict(routing_tomtom.build_params("K", DEPART, 80_000, 0))
        assert p["maxAlternatives"] == "0" and "alternativeType" not in p

    def test_parse_real_fixture(self):
        # Real truck response (Denver -> Colorado Springs, 36,000 lb, maxAlternatives=1).
        routes = routing_tomtom.parse_routes(
            load("tomtom_route_denver_cosprings.json"), DEPART, None
        )
        assert len(routes) == 2
        r = routes[0]
        assert r.distance_m == 113884 and r.duration_s == 4433 and len(r.geometry) == 1453
        assert r.progress[0].point_index == 0 and r.progress[0].travel_time_s == 0
        # progress is sparse but always ends on the last point at the summary time.
        assert r.progress[-1].point_index == len(r.geometry) - 1
        assert r.progress[-1].travel_time_s == r.duration_s

    def test_parse_real_via_fixture_indexes_span_legs(self):
        # Real response with one via point: 2 legs (1371 + 899 points). progress[].pointIndex
        # counts across the concatenated legs, which is how parse_routes joins them.
        via = LatLon(39.2, -104.6)
        (r,) = routing_tomtom.parse_routes(load("tomtom_route_via.json"), DEPART, via)
        assert len(r.geometry) == 2270 and r.via == via
        assert r.progress[-1].point_index == 2269 and r.progress[-1].travel_time_s == 8982
        idx = [p.point_index for p in r.progress]
        assert idx == sorted(idx)

    @respx.mock
    async def test_get_routes_url_and_via(self):
        route = respx.get(url__startswith=routing_tomtom.BASE_URL).mock(
            return_value=httpx.Response(200, json=load("tomtom_route_via.json"))
        )
        async with httpx.AsyncClient() as c:
            tt = routing_tomtom.TomTomRouting(c, "K")
            out = await tt.get_routes(ORIGIN, DEST, DEPART, 40_000, via=LatLon(39.9, -105.2))
        assert len(out) == 1 and out[0].via == LatLon(39.9, -105.2)
        url = str(route.calls[0].request.url)
        assert "39.739200,-104.990300:39.900000,-105.200000:40.000000,-105.500000/json" in url
        assert "maxAlternatives=0" in url and "alternativeType" not in url

    @respx.mock
    async def test_errors(self):
        respx.get(url__startswith=routing_tomtom.BASE_URL).mock(
            side_effect=[
                httpx.Response(400, json={"detailedError": {"message": "NO_ROUTE_FOUND"}}),
                httpx.Response(403, json={"detailedError": {"message": "Forbidden"}}),
                httpx.Response(200, json={"routes": []}),
            ]
        )
        async with httpx.AsyncClient() as c:
            tt = routing_tomtom.TomTomRouting(c, "K")
            with pytest.raises(NoRouteFound):
                await tt.get_routes(ORIGIN, DEST, DEPART, 1)
            with pytest.raises(ProviderError, match="Forbidden"):
                await tt.get_routes(ORIGIN, DEST, DEPART, 1)
            with pytest.raises(NoRouteFound):
                await tt.get_routes(ORIGIN, DEST, DEPART, 1)

    def test_requires_key(self):
        with pytest.raises(ProviderError):
            routing_tomtom.TomTomRouting(httpx.AsyncClient(), "")


class TestHere:
    def test_parse_fixture(self):
        routes = routing_here.parse_routes(load("here_route_synthetic.json"), DEPART, None)
        assert len(routes) == 1
        r = routes[0]
        assert r.geometry[0] == LatLon(39.7392, -104.9903)
        assert (r.distance_m, r.duration_s, r.provider) == (52000, 2400, "here")

    @respx.mock
    async def test_params_and_errors(self):
        route = respx.get(routing_here.BASE_URL).mock(
            side_effect=[
                httpx.Response(200, json=load("here_route_synthetic.json")),
                httpx.Response(401, json={"error": "Unauthorized"}),
                httpx.Response(200, json={"routes": []}),
            ]
        )
        async with httpx.AsyncClient() as c:
            here = routing_here.HereRouting(c, "K")
            out = await here.get_routes(ORIGIN, DEST, DEPART, 80_000, via=LatLon(39.9, -105.2))
            assert out[0].progress  # via route keeps section timing
            q = parse_qs(urlparse(str(route.calls[0].request.url)).query)
            assert q["transportMode"] == ["truck"] and q["vehicle[grossWeight]"] == ["36287"]
            assert q["alternatives"] == ["0"] and q["via"] == ["39.900000,-105.200000"]
            with pytest.raises(ProviderError):
                await here.get_routes(ORIGIN, DEST, DEPART, 1)
            with pytest.raises(NoRouteFound):
                await here.get_routes(ORIGIN, DEST, DEPART, 1)
        with pytest.raises(ProviderError):
            routing_here.HereRouting(httpx.AsyncClient(), "")


class TestOsrm:
    def test_parse_fixture_builds_progress(self):
        routes = routing_osrm.parse_routes(load("osrm_denver_cosprings.json"), DEPART, None)
        r = routes[0]
        assert r.provider == "osrm-dev" and len(r.geometry) > 100
        assert len(r.progress) == len(r.geometry)
        assert r.progress[-1].travel_time_s == pytest.approx(r.duration_s, rel=0.01)

    def test_not_ok(self):
        with pytest.raises(NoRouteFound):
            routing_osrm.parse_routes({"code": "NoRoute"}, DEPART, None)

    @respx.mock
    async def test_get_routes(self):
        respx.get(url__startswith=routing_osrm.BASE_URL).mock(
            side_effect=[
                httpx.Response(200, json=load("osrm_denver_cosprings.json")),
                httpx.Response(400, json={"code": "InvalidQuery"}),
            ]
        )
        async with httpx.AsyncClient() as c:
            osrm = routing_osrm.OsrmRouting(c)
            assert len(await osrm.get_routes(ORIGIN, DEST, DEPART, 1, via=LatLon(39.5, -105))) == 1
            with pytest.raises(NoRouteFound):
                await osrm.get_routes(ORIGIN, DEST, DEPART, 1)


# ---------------------------------------------------------------- geocode


class TestGeocode:
    def test_parse_tomtom(self):
        # Real typeahead response for "salt lake".
        places = geocode.parse_tomtom(load("tomtom_search_salt_lake.json"))
        assert places[0].label == "Salt Lake City, UT, US"
        assert places[0].lat == pytest.approx(40.7585, abs=1e-3)
        assert places[-1].label.endswith(", CA")

    def test_parse_photon(self):
        places = geocode.parse_photon(load("photon_salt_lake.json"))
        assert places[0].label == "Salt Lake City, Utah, US"
        assert places[0].lat == pytest.approx(40.76, abs=0.01)

    @respx.mock
    async def test_tomtom_primary_then_cached(self):
        tt = respx.get(url__startswith="https://api.tomtom.com/search/2/search/").mock(
            return_value=httpx.Response(200, json=load("tomtom_search_salt_lake.json"))
        )
        async with httpx.AsyncClient() as c:
            g = geocode.Geocoder(c, "K")
            first = await g.search("Salt Lake ")
            second = await g.search("salt lake")
        assert first == second and first[0]["provider"] == "tomtom"
        assert tt.call_count == 1

    @respx.mock
    async def test_falls_back_to_photon_on_429(self):
        respx.get(url__startswith="https://api.tomtom.com/").mock(return_value=httpx.Response(429))
        respx.get(geocode.PHOTON_URL).mock(
            return_value=httpx.Response(200, json=load("photon_salt_lake.json"))
        )
        async with httpx.AsyncClient() as c:
            out = await geocode.Geocoder(c, "K").search("salt lake")
        assert out[0]["provider"] == "photon" and len(out) <= 5

    @respx.mock
    async def test_no_key_uses_photon(self):
        respx.get(geocode.PHOTON_URL).mock(
            return_value=httpx.Response(200, json=load("photon_salt_lake.json"))
        )
        async with httpx.AsyncClient() as c:
            out = await geocode.Geocoder(c, "").search("salt lake")
        assert out[0]["provider"] == "photon"
