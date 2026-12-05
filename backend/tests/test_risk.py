"""Every threshold edge (just below / on / just above) and every load rule."""

import pytest

from routing_core.models import RiskLevel as L
from routing_core.models import WeatherSample
from routing_core.risk import classify, loaded_wind_level, rain_level, snow_level, wind_level


def sample(wind=0.0, rain=0.0, snow=0.0, gust=0.0) -> WeatherSample:
    return WeatherSample(wind_mph=wind, gust_mph=gust, rain_in_hr=rain, snow_in_hr=snow)


@pytest.mark.parametrize(
    "mph, expected",
    [
        (0, L.LOW),
        (24.9, L.LOW),
        (25, L.MODERATE),
        (25.1, L.MODERATE),
        (34, L.MODERATE),
        (34.6, L.MODERATE),  # table says 25–34; anything below 35 is Moderate
        (34.99, L.MODERATE),
        (35, L.HIGH),
        (35.1, L.HIGH),
        (44.9, L.HIGH),
        (45, L.SEVERE),
        (45.1, L.SEVERE),
        (54.9, L.SEVERE),
        (55, L.NO_TRAVEL),
        (55.1, L.NO_TRAVEL),
        (90, L.NO_TRAVEL),
    ],
)
def test_wind_thresholds(mph, expected):
    assert wind_level(mph) == expected


@pytest.mark.parametrize(
    "inches, expected",
    [
        (0, L.LOW),
        (0.099, L.LOW),
        (0.10, L.MODERATE),
        (0.101, L.MODERATE),
        (0.249, L.MODERATE),
        (0.25, L.HIGH),  # shared edge → higher level
        (0.251, L.HIGH),
        (0.499, L.HIGH),
        (0.50, L.SEVERE),  # shared edge → higher level
        (0.501, L.SEVERE),
        (0.999, L.SEVERE),
        (1.00, L.SEVERE),  # "0.50–1.00" is Severe; No Travel is strictly ">1.00"
        (1.001, L.NO_TRAVEL),
        (3.0, L.NO_TRAVEL),
    ],
)
def test_rain_thresholds(inches, expected):
    assert rain_level(inches) == expected


@pytest.mark.parametrize(
    "inches, expected",
    [
        (0, L.LOW),
        (0.49, L.LOW),
        (0.5, L.MODERATE),
        (0.51, L.MODERATE),
        (0.99, L.MODERATE),
        (1.0, L.HIGH),
        (1.01, L.HIGH),
        (1.99, L.HIGH),
        (2.0, L.SEVERE),
        (2.01, L.SEVERE),
        (2.99, L.SEVERE),
        (3.0, L.SEVERE),  # "2.0–3.0" is Severe; No Travel is strictly ">3.0"
        (3.01, L.NO_TRAVEL),
    ],
)
def test_snow_thresholds(inches, expected):
    assert snow_level(inches) == expected


class TestLoadRules:
    @pytest.mark.parametrize("load", [1, 10_000, 30_000, 80_000])
    def test_55_mph_is_no_travel_for_any_load(self, load):
        assert loaded_wind_level(55, load)[0] == L.NO_TRAVEL
        assert classify(sample(wind=55), load).level == L.NO_TRAVEL

    def test_45_mph_over_30000_is_no_travel(self):
        level, reason = loaded_wind_level(45, 30_001)
        assert level == L.NO_TRAVEL
        assert reason is not None and ">30,000 lb" in reason

    def test_exactly_30000_does_not_trigger(self):
        assert loaded_wind_level(47, 30_000) == (L.SEVERE, None)

    def test_54_9_mph_over_30000_is_no_travel(self):
        assert loaded_wind_level(54.9, 35_000)[0] == L.NO_TRAVEL

    def test_44_9_mph_over_30000_not_no_travel(self):
        # 30k rule needs 45+ mph; 40k rule doesn't apply at 35k lb.
        assert loaded_wind_level(44.9, 35_000) == (L.HIGH, None)

    def test_35_mph_over_40000_is_severe(self):
        level, reason = loaded_wind_level(35, 40_001)
        assert level == L.SEVERE
        assert reason is not None and ">40,000 lb" in reason

    def test_exactly_40000_does_not_trigger(self):
        assert loaded_wind_level(40, 40_000) == (L.HIGH, None)

    def test_34_9_mph_heavy_load_unchanged(self):
        assert loaded_wind_level(34.9, 80_000) == (L.MODERATE, None)

    def test_45_mph_over_40000_is_no_travel_not_just_severe(self):
        assert loaded_wind_level(50, 45_000)[0] == L.NO_TRAVEL

    def test_load_rule_never_lowers_level(self):
        # Heavy snow is No Travel; a wind load rule giving Severe must not lower it.
        c = classify(sample(wind=40, snow=3.5), 45_000)
        assert c.level == L.NO_TRAVEL
        assert c.wind_level == L.SEVERE

    def test_load_rules_only_raise_for_every_weight(self):
        for mph in [0, 10, 24.9, 25, 34.9, 35, 44.9, 45, 54.9, 55, 70]:
            for load in [0, 30_000, 30_001, 40_000, 40_001, 120_000]:
                assert loaded_wind_level(mph, load)[0] >= wind_level(mph)


class TestCombination:
    def test_max_of_factors(self):
        c = classify(sample(wind=26, rain=0.3, snow=0.6), 10_000)
        assert (c.wind_level, c.rain_level, c.snow_level) == (L.MODERATE, L.HIGH, L.MODERATE)
        assert c.level == L.HIGH
        assert c.reasons == ("Rain 0.30 in/hr → High",)

    def test_ties_list_every_driving_factor(self):
        c = classify(sample(wind=36, rain=0.3), 10_000)
        assert c.level == L.HIGH
        assert len(c.reasons) == 2

    def test_low_reason(self):
        c = classify(sample(wind=5), 10_000)
        assert c.level == L.LOW
        assert "below Moderate" in c.reasons[0]

    def test_gusts_do_not_change_level(self):
        assert classify(sample(wind=10, gust=70), 80_000).level == L.LOW

    def test_load_reason_text(self):
        c = classify(sample(wind=47), 35_000)
        assert c.level == L.NO_TRAVEL
        assert c.reasons == ("Wind 47 mph with 35,000 lb load (>30,000 lb) → No Travel",)

    def test_level_labels(self):
        assert [lvl.label for lvl in L] == ["Low", "Moderate", "High", "Severe", "No Travel"]
        assert L.NO_TRAVEL.key == "no_travel"
