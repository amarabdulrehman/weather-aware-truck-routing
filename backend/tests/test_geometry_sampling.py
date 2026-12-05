from datetime import UTC, datetime, timedelta

import pytest

from routing_core.geometry import (
    METERS_PER_MILE,
    bearing_deg,
    cumulative_miles,
    destination,
    haversine_miles,
    locate,
    overlap_fraction,
    perpendicular_via,
    point_at_mile,
    resample,
    simplify,
    slice_line,
)
from routing_core.models import LatLon, ProgressPoint, Route
from routing_core.sampling import RouteLine, checkpoint_miles, eta_seconds, place_checkpoints

DEPART = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
# Along the equator one degree of longitude ≈ 69.17 miles.
MILES_PER_DEG_EQ = haversine_miles(LatLon(0, 0), LatLon(0, 1))


def equator_route(deg: float = 3.0, vertices: int = 7, duration_s: float = 3 * 3600) -> Route:
    pts = [LatLon(0.0, deg * i / (vertices - 1)) for i in range(vertices)]
    total_m = cumulative_miles(pts)[-1] * METERS_PER_MILE
    return Route(
        geometry=pts, distance_m=total_m, duration_s=duration_s, depart_at=DEPART, provider="test"
    )


class TestGeometry:
    def test_haversine_known_distance(self):
        # Denver → Salt Lake City ≈ 371 miles great-circle.
        d = haversine_miles(LatLon(39.7392, -104.9903), LatLon(40.7608, -111.8910))
        assert d == pytest.approx(371, abs=3)

    def test_cumulative(self):
        cum = cumulative_miles([LatLon(0, 0), LatLon(0, 1), LatLon(0, 2)])
        assert cum[0] == 0
        assert cum[2] == pytest.approx(2 * MILES_PER_DEG_EQ)

    def test_locate_clamps(self):
        cum = [0.0, 10.0, 20.0]
        assert locate(cum, -5) == (0, 0.0)
        assert locate(cum, 25) == (1, 1.0)
        assert locate(cum, 15) == (1, 0.5)
        assert locate([0.0], 3) == (0, 0.0)

    def test_point_at_mile_interpolates_between_vertices(self):
        pts = [LatLon(0, 0), LatLon(0, 2)]
        cum = cumulative_miles(pts)
        p = point_at_mile(pts, cum, cum[-1] / 4)
        assert p.lon == pytest.approx(0.5)

    def test_slice_line(self):
        pts = [LatLon(0, i) for i in range(5)]
        cum = cumulative_miles(pts)
        part = slice_line(pts, cum, cum[1] / 2, cum[3])
        assert part[0].lon == pytest.approx(0.5)
        assert [p.lon for p in part[1:]] == pytest.approx([1, 2, 3])

    def test_destination_and_bearing_roundtrip(self):
        start = LatLon(40, -100)
        end = destination(start, 90, 50)
        assert haversine_miles(start, end) == pytest.approx(50, rel=1e-6)
        assert bearing_deg(start, end) == pytest.approx(90, abs=0.5)

    def test_perpendicular_via_offsets_from_midpoint(self):
        o, d = LatLon(0, 0), LatLon(0, 2)
        left = perpendicular_via(o, d, 0.15)
        right = perpendicular_via(o, d, -0.15)
        assert left.lat > 0 > right.lat  # heading east: left is north
        assert left.lon == pytest.approx(1, abs=1e-6)
        assert haversine_miles(LatLon(0, 1), left) == pytest.approx(0.15 * haversine_miles(o, d))

    def test_simplify_drops_collinear(self):
        pts = [LatLon(0, i * 0.1) for i in range(50)] + [LatLon(1, 5)]
        keep = simplify(pts, 0.001)
        assert keep[0] == 0 and keep[-1] == len(pts) - 1
        assert len(keep) <= 4
        assert simplify(pts[:2], 0.1) == [0, 1]

    def test_simplify_duplicate_endpoints(self):
        pts = [LatLon(0, 0), LatLon(1, 1), LatLon(0, 0)]
        assert simplify(pts, 0.01) == [0, 1, 2]

    def test_resample(self):
        pts = [LatLon(0, 0), LatLon(0, 1)]
        out = resample(pts, cumulative_miles(pts), 10)
        assert out[0] == pts[0] and out[-1].lon == pytest.approx(1)
        assert len(out) == 8  # 69.17 mi / 10 → 7 steps
        assert resample([LatLon(1, 1)], [0.0], 5) == [LatLon(1, 1)]

    def test_overlap(self):
        a = [LatLon(0, i / 100) for i in range(101)]
        far = [LatLon(1, i / 100) for i in range(101)]
        assert overlap_fraction(a, a, 0.6) == 1.0
        assert overlap_fraction(a, far, 0.6) == 0.0
        assert overlap_fraction([], a, 0.6) == 0.0


class TestCheckpointMiles:
    @pytest.mark.parametrize("interval", [10, 25, 50])
    def test_spacing_and_endpoints(self, interval):
        miles = checkpoint_miles(207.3, interval)
        assert miles[0] == 0
        assert miles[-1] == 207.3
        inner = miles[1:-1]
        assert inner == [interval * k for k in range(1, len(inner) + 1)]
        assert all(m < 207.3 for m in inner)

    def test_exact_multiple_has_no_duplicate_end(self):
        assert checkpoint_miles(50, 25) == [0, 25, 50]

    def test_short_trip(self):
        assert checkpoint_miles(3, 25) == [0, 3]

    def test_zero_length(self):
        assert checkpoint_miles(0, 25) == [0]

    def test_bad_interval(self):
        with pytest.raises(ValueError):
            checkpoint_miles(10, 0)


class TestPlaceCheckpoints:
    @pytest.mark.parametrize("interval", [10, 25, 50])
    def test_checkpoints_land_at_right_distance(self, interval):
        route = equator_route()
        line = RouteLine.from_route(route)
        cps, method = place_checkpoints(route, line, interval)
        assert method == "proportional"
        assert cps[0].point == route.geometry[0]
        assert cps[-1].point.lon == pytest.approx(3.0)
        for cp in cps[1:-1]:
            # Distance from origin along the line equals the milepost.
            assert haversine_miles(route.geometry[0], cp.point) == pytest.approx(cp.mile, rel=1e-4)
            assert cp.mile % interval == 0

    def test_interpolates_between_sparse_vertices(self):
        route = equator_route(deg=3, vertices=2)  # a single 207-mile segment
        line = RouteLine.from_route(route)
        cps, _ = place_checkpoints(route, line, 25)
        assert len(cps) == 10  # 0,25..200, end
        assert cps[1].point.lon == pytest.approx(25 / MILES_PER_DEG_EQ, rel=1e-4)

    def test_provider_length_scaling(self):
        route = equator_route()
        route.distance_m *= 1.02  # provider says 2% longer than the haversine sum
        line = RouteLine.from_route(route)
        assert line.total_miles == pytest.approx(route.distance_m / METERS_PER_MILE)

    def test_proportional_eta(self):
        route = equator_route(duration_s=4 * 3600)
        line = RouteLine.from_route(route)
        cps, _ = place_checkpoints(route, line, 50)
        total = line.total_miles
        for cp in cps:
            expected = DEPART + timedelta(seconds=4 * 3600 * cp.mile / total)
            assert abs((cp.eta - expected).total_seconds()) < 1
        assert cps[-1].eta == DEPART + timedelta(hours=4)

    def test_progress_eta_uses_provider_times(self):
        # First half driven in 1 h, second half in 3 h (e.g. mountain grade).
        route = equator_route(vertices=3, duration_s=4 * 3600)
        route.progress = [ProgressPoint(0, 0), ProgressPoint(1, 3600), ProgressPoint(2, 4 * 3600)]
        line = RouteLine.from_route(route)
        secs, method = eta_seconds(route, line)
        assert method == "provider_progress"
        assert secs == pytest.approx([0, 3600, 14400])
        cps, _ = place_checkpoints(route, line, 10)
        quarter = line.total_miles / 4
        mid = next(c for c in cps if c.mile >= quarter)
        expected = 3600 * mid.mile / (line.total_miles / 2)
        assert (mid.eta - DEPART).total_seconds() == pytest.approx(expected, rel=1e-6)

    def test_bad_progress_falls_back(self):
        route = equator_route()
        route.progress = [ProgressPoint(99, 10)]
        _, method = eta_seconds(route, RouteLine.from_route(route))
        assert method == "proportional"

    def test_degenerate_route(self):
        p = LatLon(1, 1)
        route = Route([p, p], 0, 0, DEPART, "test")
        line = RouteLine.from_route(route)
        cps, method = place_checkpoints(route, line, 25)
        assert len(cps) == 1 and cps[0].eta == DEPART
        assert method == "proportional"
