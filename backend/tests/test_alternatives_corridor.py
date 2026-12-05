import itertools
from datetime import UTC, datetime, timedelta

from routing_core.alternatives import add_distinct, is_duplicate, shared_fraction, via_points
from routing_core.corridor import FRAME_HOURS, MISSING, build_frames, corridor_grid, snap
from routing_core.geometry import METERS_PER_MILE, cumulative_miles, haversine_miles
from routing_core.models import LatLon, Route, WeatherSample
from routing_core.sampling import RouteLine

T0 = datetime(2026, 12, 7, tzinfo=UTC)


def route(points: list[LatLon]) -> Route:
    miles = cumulative_miles(points)[-1]
    return Route(points, miles * METERS_PER_MILE, miles * 60, T0, "test")


STRAIGHT = route([LatLon(40, -100 + i * 0.05) for i in range(41)])  # ~106 mi east
NEAR_COPY = route([LatLon(40.001, -100 + i * 0.05) for i in range(41)])
DETOUR = route([LatLon(40, -100), LatLon(40.8, -99.5), LatLon(40.8, -98.5), LatLon(40, -98)])


class TestDedupe:
    def test_identical_is_duplicate(self):
        assert shared_fraction(STRAIGHT, STRAIGHT) == 1.0
        assert is_duplicate(STRAIGHT, NEAR_COPY)

    def test_different_is_distinct(self):
        assert not is_duplicate(STRAIGHT, DETOUR)

    def test_add_distinct_skips_dupes_and_caps(self):
        far = route([LatLon(41.5, -100 + i * 0.05) for i in range(41)])
        out = add_distinct([STRAIGHT], [NEAR_COPY, DETOUR, far], limit=2)
        assert out == [STRAIGHT, DETOUR]

    def test_add_distinct_ignores_empty_geometry(self):
        empty = Route([LatLon(1, 1)], 0, 0, T0, "test")
        assert add_distinct([], [empty]) == []

    def test_via_points(self):
        vias = via_points(LatLon(40, -100), LatLon(40, -98), (0.15, -0.15))
        assert vias[0].lat > 40 > vias[1].lat


class TestCorridor:
    def test_snap(self):
        assert snap(LatLon(40.024, -99.976)) == LatLon(40.0, -100.0)
        assert snap(LatLon(40.026, -99.974)) == LatLon(40.05, -99.95)

    def test_grid_is_uniform_band_around_routes(self):
        lines = [RouteLine.from_route(STRAIGHT), RouteLine.from_route(NEAR_COPY)]
        grid = corridor_grid(lines)
        pts = grid.points
        assert len(pts) == len(set(pts)) and grid.cell_miles == 12
        # Every point is within the 30-mile band of the route...
        assert all(min(haversine_miles(p, q) for q in STRAIGHT.geometry) <= 31 for p in pts)
        # ...and rows reach at least ~20 mi either side (12-mi rows inside a 30-mi band).
        lats = [p.lat for p in pts]
        assert min(lats) < 39.7 and max(lats) > 40.3
        # Uniform lattice: distinct latitude rows are evenly spaced (12 mi ≈ 0.174°).
        rows = sorted(set(lats))
        gaps = {round(b - a, 3) for a, b in itertools.pairwise(rows)}
        assert max(gaps) - min(gaps) < 0.002
        # A near-identical second route adds (almost) no extra points.
        assert abs(len(pts) - len(corridor_grid([lines[0]]).points)) <= 2

    def test_grid_respects_cap(self):
        long = route([LatLon(40, -120 + i * 0.1) for i in range(301)])  # ~1500 mi
        grid = corridor_grid([RouteLine.from_route(long)], max_points=150)
        assert 0 < len(grid.points) <= 150
        assert grid.cell_miles > 12

    def test_frames_layout_and_missing(self):
        pts = [LatLon(40, -100), LatLon(41, -100)]

        def lookup(p: LatLon, t: datetime) -> WeatherSample | None:
            if p.lat == 41 and t >= T0 + timedelta(hours=40):
                return None  # beyond forecast horizon
            wind = 50.0 if t == T0 + timedelta(hours=3) else 10.0
            return WeatherSample(wind, wind + 10, 0.3, 0.0)

        f = build_frames(pts, T0, 35_000, lookup)
        n = len(pts)
        assert f.hours == FRAME_HOURS == 49
        assert len(f.risk) == FRAME_HOURS * n
        assert f.risk[0] == 2  # rain 0.3 → High
        assert f.risk[3 * n] == 4  # 50 mph + 35k lb → No Travel (same rules as checkpoints)
        assert f.wind_level[3 * n] == 4 and f.rain_level[3 * n] == 2
        assert f.gust[3 * n] == 60.0
        assert f.risk[40 * n + 1] == MISSING
        assert f.risk[40 * n] == 2
