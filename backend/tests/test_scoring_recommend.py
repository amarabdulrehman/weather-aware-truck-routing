from datetime import UTC, datetime

import pytest

from routing_core.models import (
    Checkpoint,
    Classification,
    LatLon,
    RiskLevel,
    RouteScore,
    ScoredCheckpoint,
    WeatherSample,
)
from routing_core.recommend import MILES_TOLERANCE, rank, recommend
from routing_core.scoring import average_risk, risk_miles, stretches

L = RiskLevel
T0 = datetime(2026, 12, 7, tzinfo=UTC)
CALM = WeatherSample(0, 0, 0, 0)


def cp(mile: float, level: RiskLevel) -> ScoredCheckpoint:
    return ScoredCheckpoint(
        Checkpoint(mile, LatLon(0, 0), T0),
        CALM,
        Classification(level, level, L.LOW, L.LOW, ()),
    )


def score(label: str, nt=0.0, severe=0.0, high=0.0, avg=0.0, hours=10.0) -> RouteScore:
    miles = {lvl: 0.0 for lvl in L}
    miles[L.NO_TRAVEL], miles[L.SEVERE], miles[L.HIGH] = nt, severe, high
    return RouteScore(label.lower(), label, miles, avg, hours * 3600)


class TestScoring:
    def test_conservative_stretch_rule(self):
        parts = stretches([cp(0, L.LOW), cp(25, L.SEVERE), cp(50, L.LOW), cp(60, L.MODERATE)])
        assert [s.level for s in parts] == [L.SEVERE, L.SEVERE, L.MODERATE]

    def test_risk_miles_sum_to_route_length(self):
        cps = [cp(0, L.LOW), cp(25, L.HIGH), cp(50, L.LOW), cp(75, L.NO_TRAVEL), cp(83.7, L.LOW)]
        totals = risk_miles(stretches(cps))
        assert set(totals) == set(L)
        assert sum(totals.values()) == pytest.approx(83.7)
        assert totals[L.HIGH] == 50
        assert totals[L.NO_TRAVEL] == pytest.approx(33.7)
        assert totals[L.MODERATE] == 0

    def test_average_risk_distance_weighted(self):
        cps = [cp(0, L.LOW), cp(10, L.LOW), cp(40, L.HIGH)]
        parts = stretches(cps)  # 10 mi Low, 30 mi High
        assert average_risk(parts, cps) == pytest.approx((0 * 10 + 2 * 30) / 40)

    def test_average_risk_degenerate(self):
        cps = [cp(0, L.MODERATE)]
        assert average_risk(stretches(cps), cps) == 1.0
        assert average_risk([], []) == 0.0


class TestRanking:
    def test_no_travel_first(self):
        a = score("A", nt=10)
        b = score("B", nt=0, severe=200)
        assert [r.label for r in rank([a, b])] == ["B", "A"]

    def test_severe_miles(self):
        a = score("A", severe=42, hours=9)
        b = score("B", severe=0, hours=10)
        rec = recommend([a, b])
        assert rec.best.label == "B"
        assert rec.deciding_key == "severe_miles"
        assert rec.explanation == (
            "Route B recommended: 0 Severe miles (Route A: 42), and only 1 h longer."
        )

    def test_high_miles(self):
        a = score("A", severe=5, high=80)
        b = score("B", severe=5, high=20, hours=11)
        rec = recommend([a, b])
        assert rec.best.label == "B" and rec.deciding_key == "high_miles"
        assert "20 High miles (Route A: 80)" in rec.explanation

    def test_average_risk(self):
        a = score("A", avg=0.8, hours=9.5)
        b = score("B", avg=0.42)
        rec = recommend([a, b])
        assert rec.best.label == "B" and rec.deciding_key == "average_risk"
        assert "0.42 (Route A: 0.80)" in rec.explanation
        assert "30 min longer" in rec.explanation

    def test_travel_time(self):
        a = score("A", hours=10)
        b = score("B", hours=9.7)
        rec = recommend([a, b])
        assert rec.best.label == "B" and rec.deciding_key == "duration_s"
        assert "18 min faster" in rec.explanation

    def test_tolerance_falls_through(self):
        # 0.3 severe-mile difference is noise; decide on travel time instead.
        a = score("A", severe=10.0, hours=8)
        b = score("B", severe=10.3, hours=9)
        rec = recommend([b, a])
        assert rec.best.label == "A" and rec.deciding_key == "duration_s"
        assert MILES_TOLERANCE > 0.3

    def test_beyond_tolerance_decides(self):
        a = score("A", severe=10.0, hours=9)
        b = score("B", severe=10.6, hours=8)
        assert recommend([a, b]).best.label == "A"

    def test_full_tie_keeps_provider_order(self):
        rec = recommend([score("A"), score("B")])
        assert rec.best.label == "A"
        assert rec.deciding_key is None
        assert "equivalent" in rec.explanation

    def test_three_routes(self):
        a, b, c = score("A", high=50), score("B", severe=1), score("C", high=10)
        assert [r.label for r in rank([a, b, c])] == ["C", "A", "B"]

    def test_single_route(self):
        rec = recommend([score("A")])
        assert rec.explanation == "Route A is the only route available for this trip."
        assert not rec.all_no_travel

    def test_all_routes_no_travel(self):
        rec = recommend([score("A", nt=40), score("B", nt=12, hours=12)])
        assert rec.all_no_travel
        assert rec.best.label == "B"
        assert rec.explanation.startswith("Not recommended to depart at this time")
        assert "12 No-Travel miles (Route A: 40)" in rec.explanation

    def test_some_no_travel_not_flagged(self):
        assert not recommend([score("A", nt=40), score("B")]).all_no_travel

    def test_long_time_and_same_time_wording(self):
        rec = recommend([score("A", severe=9, hours=5), score("B", hours=7.25)])
        assert "2 h 15 min longer" in rec.explanation
        rec = recommend([score("A", severe=9), score("B")])
        assert "about the same drive time" in rec.explanation

    def test_empty(self):
        with pytest.raises(ValueError):
            recommend([])
