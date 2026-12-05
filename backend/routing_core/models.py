"""Plain dataclasses shared by every layer. No Django, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum


class RiskLevel(IntEnum):
    """Ordered risk levels. The integer value is the 0–4 score used for averages."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return _LABELS[self]

    @property
    def key(self) -> str:
        return self.name.lower()


_LABELS = {
    RiskLevel.LOW: "Low",
    RiskLevel.MODERATE: "Moderate",
    RiskLevel.HIGH: "High",
    RiskLevel.SEVERE: "Severe",
    RiskLevel.NO_TRAVEL: "No Travel",
}


@dataclass(frozen=True, slots=True)
class LatLon:
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class ProgressPoint:
    """Provider-reported travel time to a polyline vertex (TomTom `progress[]`)."""

    point_index: int
    travel_time_s: float


@dataclass(slots=True)
class Route:
    """A route as returned by a routing provider, before any weather scoring."""

    geometry: list[LatLon]
    distance_m: float
    duration_s: float
    depart_at: datetime
    provider: str
    progress: list[ProgressPoint] = field(default_factory=list)
    via: LatLon | None = None


@dataclass(frozen=True, slots=True)
class WeatherSample:
    """Hourly weather at one place and time, already in rule units."""

    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float


@dataclass(frozen=True, slots=True)
class Classification:
    level: RiskLevel
    wind_level: RiskLevel
    rain_level: RiskLevel
    snow_level: RiskLevel
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Checkpoint:
    mile: float
    point: LatLon
    eta: datetime


@dataclass(frozen=True, slots=True)
class ScoredCheckpoint:
    checkpoint: Checkpoint
    weather: WeatherSample
    classification: Classification


@dataclass(frozen=True, slots=True)
class RouteScore:
    """Everything the recommender needs to rank one route."""

    route_id: str
    label: str
    risk_miles: dict[RiskLevel, float]
    average_risk: float
    duration_s: float

    @property
    def no_travel_miles(self) -> float:
        return self.risk_miles[RiskLevel.NO_TRAVEL]

    @property
    def severe_miles(self) -> float:
        return self.risk_miles[RiskLevel.SEVERE]

    @property
    def high_miles(self) -> float:
        return self.risk_miles[RiskLevel.HIGH]
