"""Weather + load risk classification for a single place and time.

Boundary rule: the spec's table shares edges between levels (e.g. rain 0.25 is in
both "0.10–0.25" and "0.25–0.50"). A value exactly on a shared edge goes to the
HIGHER (safer) level. Outer "No Travel" edges are taken literally from the table:
wind uses "≥55" (inclusive) while rain and snow use ">1.00" / ">3.0" (exclusive).
"""

from __future__ import annotations

from .models import Classification, RiskLevel, WeatherSample

L = RiskLevel

# Load rules use strict ">" exactly as written in the spec.
LOAD_NO_TRAVEL_LB = 30_000  # 45–54 mph + load > 30,000 lb → No Travel
LOAD_SEVERE_LB = 40_000  # 35–44 mph + load > 40,000 lb → at least Severe


def wind_level(mph: float) -> RiskLevel:
    if mph >= 55:
        return L.NO_TRAVEL
    if mph >= 45:
        return L.SEVERE
    if mph >= 35:
        return L.HIGH
    if mph >= 25:
        return L.MODERATE
    return L.LOW


def rain_level(in_hr: float) -> RiskLevel:
    if in_hr > 1.00:
        return L.NO_TRAVEL
    if in_hr >= 0.50:
        return L.SEVERE
    if in_hr >= 0.25:
        return L.HIGH
    if in_hr >= 0.10:
        return L.MODERATE
    return L.LOW


def snow_level(in_hr: float) -> RiskLevel:
    if in_hr > 3.0:
        return L.NO_TRAVEL
    if in_hr >= 2.0:
        return L.SEVERE
    if in_hr >= 1.0:
        return L.HIGH
    if in_hr >= 0.5:
        return L.MODERATE
    return L.LOW


def loaded_wind_level(mph: float, load_lb: float) -> tuple[RiskLevel, str | None]:
    """Wind level after the load rules. Load rules only ever raise the level.

    Returns the level and, if a load rule changed it, the reason text.
    """
    base = wind_level(mph)
    if mph >= 55:
        return base, None  # already No Travel for any load
    if mph >= 45 and load_lb > LOAD_NO_TRAVEL_LB:
        return L.NO_TRAVEL, (
            f"Wind {mph:.0f} mph with {load_lb:,.0f} lb load (>30,000 lb) → No Travel"
        )
    if mph >= 35 and load_lb > LOAD_SEVERE_LB and base < L.SEVERE:
        return L.SEVERE, f"Wind {mph:.0f} mph with {load_lb:,.0f} lb load (>40,000 lb) → Severe"
    return base, None


def classify(sample: WeatherSample, load_lb: float) -> Classification:
    """Checkpoint level = max(wind-with-load, rain, snow), with human-readable reasons."""
    wind, load_reason = loaded_wind_level(sample.wind_mph, load_lb)
    rain = rain_level(sample.rain_in_hr)
    snow = snow_level(sample.snow_in_hr)
    level = max(wind, rain, snow)

    reasons: list[str] = []
    if level == L.LOW:
        reasons.append("Wind, rain and snow all below Moderate thresholds")
    else:
        if wind == level:
            reasons.append(load_reason or f"Wind {sample.wind_mph:.0f} mph → {wind.label}")
        if rain == level:
            reasons.append(f"Rain {sample.rain_in_hr:.2f} in/hr → {rain.label}")
        if snow == level:
            reasons.append(f"Snow {sample.snow_in_hr:.2f} in/hr → {snow.label}")
    return Classification(
        level=level, wind_level=wind, rain_level=rain, snow_level=snow, reasons=tuple(reasons)
    )
