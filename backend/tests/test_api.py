"""Planner orchestration and HTTP endpoints with fake providers (no network)."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.test import AsyncClient

from api import planner, views
from api.planner import PlanError, PlanRequest, find_routes
from api.routing import FallbackRouting, build_routing_provider
from providers.base import NoRouteFound, ProviderError
from providers.weather_openmeteo import HourlySeries
from routing_core.geometry import METERS_PER_MILE, cumulative_miles
from routing_core.models import LatLon, Route

NOW = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
DEPART = NOW + timedelta(hours=2)
ORIGIN, DEST = LatLon(40.0, -100.0), LatLon(40.0, -98.0)


def line_route(lat_offset: float, hours: float, via: LatLon | None = None) -> Route:
    pts = [ORIGIN, LatLon(40.0 + lat_offset, -99.0), DEST]
    miles = cumulative_miles(pts)[-1]
    return Route(pts, miles * METERS_PER_MILE, hours * 3600, DEPART, "fake", via=via)


class FakeProvider:
    name = "fake"

    def __init__(self, primary: list[Route], via_routes=None, via_error=None):
        self.primary, self.via_routes, self.via_error = primary, via_routes or [], via_error
        self.calls: list[LatLon | None] = []

    async def get_routes(
        self, origin, destination, depart_at, weight_lb, *, via=None, alternatives=2
    ):
        self.calls.append(via)
        if via is None:
            return [
                Route(r.geometry, r.distance_m, r.duration_s, depart_at, "fake")
                for r in self.primary
            ]
        if self.via_error:
            raise self.via_error
        r = self.via_routes.pop(0) if self.via_routes else line_route(0.0, 3)
        return [Route(r.geometry, r.distance_m, r.duration_s, depart_at, "fake", via=via)]


class FakeWeather:
    """Calm everywhere except a 60 mph wind band north of 40.5°N."""

    def __init__(self, windy_lat: float = 40.5):
        self.windy_lat = windy_lat

    async def series_for(self, points, until, now=None):
        start = NOW.replace(hour=0)
        hours = 24 * 5
        out = {}
        for p in points:
            wind = 60.0 if p.lat > self.windy_lat else 5.0
            out[p] = HourlySeries(
                start, [wind] * hours, [wind + 5] * hours, [0.0] * hours, [0.0] * hours
            )
        return out


def req(**kw) -> PlanRequest:
    base = dict(
        origin=ORIGIN,
        destination=DEST,
        origin_label="A",
        destination_label="B",
        depart_at=DEPART,
        load_lb=20_000,
        interval_miles=25,
    )
    base.update(kw)
    return PlanRequest(**base)


# ---------------------------------------------------------------- planner


class TestFindRoutes:
    async def test_generates_via_routes_when_provider_returns_one(self):
        p = FakeProvider(
            [line_route(0.0, 2)], via_routes=[line_route(0.6, 3), line_route(-0.6, 3.5)]
        )
        routes, warnings = await find_routes(p, req())
        assert len(routes) == 3 and warnings == []
        assert p.calls[0] is None and all(v is not None for v in p.calls[1:])
        assert routes[0].via is None and routes[1].via is not None

    async def test_warns_when_fewer_than_three_distinct(self):
        p = FakeProvider([line_route(0.0, 2)])  # every via returns the same geometry
        routes, warnings = await find_routes(p, req())
        assert len(routes) == 1
        assert warnings == ["Only 1 distinct route exists for this trip."]
        assert len(p.calls) == 5  # primary + ±15% + ±30%

    async def test_two_routes_wording_and_via_failures_are_skipped(self):
        p = FakeProvider([line_route(0.0, 2), line_route(0.6, 3)], via_error=NoRouteFound())
        routes, warnings = await find_routes(p, req())
        assert len(routes) == 2
        assert warnings == ["Only 2 distinct routes exist for this trip."]

    async def test_unexpected_errors_propagate(self):
        p = FakeProvider([line_route(0.0, 2)], via_error=RuntimeError("bug"))
        with pytest.raises(RuntimeError):
            await find_routes(p, req())


class TestPlanTrip:
    async def test_end_to_end_payload(self):
        p = FakeProvider([line_route(0.0, 2), line_route(0.8, 2.2), line_route(-0.6, 3)])
        out = await planner.plan_trip(req(load_lb=20_000), p, FakeWeather(), now=NOW)
        assert [r["label"] for r in out["routes"]] == ["A", "B", "C"]
        a, b = out["routes"][0], out["routes"][1]
        # Route B passes 40.8°N: 60 mph wind → No Travel there.
        assert b["risk_miles"]["no_travel"] > 0 and a["risk_miles"]["no_travel"] == 0
        assert out["recommended_route_id"] == "a"
        assert out["recommendation_explanation"].startswith("Route A recommended")
        for r in out["routes"]:
            assert sum(r["risk_miles"].values()) == pytest.approx(r["distance_miles"], abs=0.3)
            cps = r["checkpoints"]
            assert cps[0]["mile"] == 0 and cps[-1]["mile"] == r["distance_miles"]
            assert all(c["eta_utc"].endswith("Z") for c in cps)
            assert {s["level"] for s in r["segments"]} <= {
                "low",
                "moderate",
                "high",
                "severe",
                "no_travel",
            }
            assert r["geometry"]["type"] == "LineString"
        assert out["not_recommended"] is False and out["plan_id"]

    async def test_all_routes_no_travel(self):
        p = FakeProvider([line_route(0.0, 2), line_route(0.8, 2.2)], via_error=NoRouteFound())
        out = await planner.plan_trip(req(), p, FakeWeather(windy_lat=0), now=NOW)
        assert out["not_recommended"] is True
        assert (
            out["no_travel_checkpoints"] and "Not recommended" in out["recommendation_explanation"]
        )

    async def test_beyond_horizon(self):
        p = FakeProvider([line_route(0.0, 2)])
        with pytest.raises(PlanError, match="forecast horizon"):
            await planner.plan_trip(
                req(depart_at=NOW + timedelta(days=16)), p, FakeWeather(), now=NOW
            )

    async def test_missing_forecast_hour(self):
        class Short(FakeWeather):
            async def series_for(self, points, until, now=None):
                return {p: HourlySeries(NOW, [1.0], [1.0], [0.0], [0.0]) for p in points}

        p = FakeProvider([line_route(0.0, 2)])
        with pytest.raises(PlanError, match="No forecast"):
            await planner.plan_trip(req(), p, Short(), now=NOW)

    async def test_corridor_frames_from_stored_plan(self):
        p = FakeProvider([line_route(0.0, 2), line_route(0.8, 2.2), line_route(-0.6, 3)])
        out = await planner.plan_trip(req(load_lb=20_000), p, FakeWeather(), now=NOW)
        frames = await planner.corridor_forecast(out["plan_id"], FakeWeather(), now=NOW)
        n = len(frames["points"]) // 2
        assert frames["hours"] == 49 and len(frames["risk"]) == 49 * n
        assert 4 in frames["risk"] and 0 in frames["risk"]

    async def test_corridor_expired(self):
        with pytest.raises(PlanError) as exc:
            await planner.corridor_forecast("0" * 32, FakeWeather())
        assert exc.value.status == 404


class TestRoutingFactory:
    async def test_fallback_moves_on_and_keeps_no_route(self):
        class Broken:
            name = "broken"

            async def get_routes(self, *a, **k):
                raise ProviderError("down")

        ok = FakeProvider([line_route(0.0, 2)])
        fb = FallbackRouting([Broken(), ok])
        assert len(await fb.get_routes(ORIGIN, DEST, DEPART, 1)) == 1 and fb.name == "fake"
        with pytest.raises(ProviderError, match="down"):
            await FallbackRouting([Broken()]).get_routes(ORIGIN, DEST, DEPART, 1)

        class NoRoute:
            name = "nr"

            async def get_routes(self, *a, **k):
                raise NoRouteFound()

        with pytest.raises(NoRouteFound):
            await FallbackRouting([NoRoute(), ok]).get_routes(ORIGIN, DEST, DEPART, 1)

    def test_build(self, settings):
        settings.ROUTING_PROVIDER, settings.TOMTOM_API_KEY, settings.HERE_API_KEY = (
            "tomtom",
            "t",
            "h",
        )
        assert isinstance(build_routing_provider(None), FallbackRouting)
        settings.ROUTING_PROVIDER = "here"
        assert build_routing_provider(None).name == "here"
        settings.HERE_API_KEY = ""
        settings.ROUTING_PROVIDER = "tomtom"
        assert build_routing_provider(None).name == "tomtom"
        settings.ROUTING_PROVIDER = "osrm"
        assert build_routing_provider(None).name == "osrm-dev"
        settings.ROUTING_PROVIDER, settings.TOMTOM_API_KEY = "tomtom", ""
        with pytest.raises(ProviderError):
            build_routing_provider(None)


# ---------------------------------------------------------------- HTTP


def body(**overrides):
    b = {
        "origin": {"lat": 40.0, "lon": -100.0, "label": "A"},
        "destination": {"lat": 40.0, "lon": -98.0, "label": "B"},
        "depart_at": DEPART.isoformat(),
        "load_weight_lb": 30_000,
        "interval_miles": 25,
    }
    b.update(overrides)
    return b


@pytest.fixture
def fakes(monkeypatch):
    provider = FakeProvider([line_route(0.0, 2), line_route(0.8, 2.2), line_route(-0.6, 3)])
    monkeypatch.setattr(views, "build_routing_provider", lambda client: provider)
    monkeypatch.setattr(views, "weather_client", lambda client: FakeWeather())
    return provider


class TestEndpoints:
    async def test_health(self):
        r = await AsyncClient().get("/api/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"

    async def test_plan_and_corridor(self, fakes):
        c = AsyncClient()
        r = await c.post("/api/plan", json.dumps(body()), content_type="application/json")
        assert r.status_code == 200, r.content
        data = r.json()
        assert len(data["routes"]) == 3 and data["routing_provider"] == "fake"
        r2 = await c.post(
            "/api/corridor-forecast",
            json.dumps({"plan_id": data["plan_id"]}),
            content_type="application/json",
        )
        assert r2.status_code == 200 and r2.json()["hours"] == 49

    @pytest.mark.parametrize(
        "overrides, message",
        [
            ({"depart_at": (NOW - timedelta(hours=3)).isoformat()}, "in the past"),
            ({"depart_at": DEPART.replace(tzinfo=None).isoformat()}, "timezone offset"),
            ({"depart_at": (NOW + timedelta(days=20)).isoformat()}, "forecast horizon"),
            ({"load_weight_lb": 0}, "greater than 0"),
            ({"load_weight_lb": 130_000}, "at most 120,000"),
            ({"interval_miles": 30}, "Interval miles"),
            ({"destination": {"lat": 40.0, "lon": -100.0}}, "same place"),
            ({"origin": {"lat": 95, "lon": 0}}, "Origin lat"),
        ],
    )
    async def test_plan_validation(self, fakes, overrides, message):
        r = await AsyncClient().post(
            "/api/plan", json.dumps(body(**overrides)), content_type="application/json"
        )
        assert r.status_code == 400
        assert message in r.json()["error"], r.json()

    async def test_bad_json(self):
        r = await AsyncClient().post("/api/plan", "{nope", content_type="application/json")
        assert r.status_code == 400 and "valid JSON" in r.json()["error"]

    async def test_provider_error_is_friendly(self, monkeypatch):
        class Down:
            name = "down"

            async def get_routes(self, *a, **k):
                raise ProviderError("TomTom routing is unavailable right now. Please try again.")

        monkeypatch.setattr(views, "build_routing_provider", lambda client: Down())
        r = await AsyncClient().post(
            "/api/plan", json.dumps(body()), content_type="application/json"
        )
        assert r.status_code == 502 and "unavailable" in r.json()["error"]

    async def test_corridor_errors(self):
        c = AsyncClient()
        r = await c.post(
            "/api/corridor-forecast", json.dumps({"plan_id": "x"}), content_type="application/json"
        )
        assert r.status_code == 400
        r = await c.post(
            "/api/corridor-forecast",
            json.dumps({"plan_id": "a" * 32}),
            content_type="application/json",
        )
        assert r.status_code == 404 and "expired" in r.json()["error"]

    async def test_geocode(self, monkeypatch):
        async def fake_search(self, q):
            return [{"label": q, "lat": 1.0, "lon": 2.0, "provider": "photon"}]

        monkeypatch.setattr("providers.geocode.Geocoder.search", fake_search)
        c = AsyncClient()
        assert (await c.get("/api/geocode", {"q": "de"})).status_code == 400
        r = await c.get("/api/geocode", {"q": "denver"})
        assert r.status_code == 200 and r.json()["results"][0]["label"] == "denver"

    async def test_methods(self):
        assert (await AsyncClient().get("/api/plan")).status_code == 405


async def test_weather_client_reads_proxy_settings(settings):
    settings.OPEN_METEO_URL = "https://wx.example.workers.dev/v1/forecast"
    settings.OPEN_METEO_PROXY_TOKEN = "t"
    settings.OPEN_METEO_API_KEY = ""
    async with httpx.AsyncClient() as c:
        wc = views.weather_client(c)
    assert wc._url == settings.OPEN_METEO_URL
    assert wc._headers == {"X-Proxy-Token": "t"} and wc._api_key == ""
