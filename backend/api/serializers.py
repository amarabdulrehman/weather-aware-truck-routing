from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from providers.weather_openmeteo import horizon_end
from routing_core.geometry import haversine_miles
from routing_core.models import LatLon

MAX_LOAD_LB = 120_000
PAST_GRACE = timedelta(minutes=5)  # tolerate clock skew / slow form submits


class PlaceSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    label = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class PlanSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    depart_at = serializers.DateTimeField()
    load_weight_lb = serializers.FloatField()
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50])

    def validate_depart_at(self, value: datetime) -> datetime:
        raw = self.initial_data.get("depart_at")
        parsed = parse_datetime(raw) if isinstance(raw, str) else None
        if parsed is None or parsed.tzinfo is None:
            raise serializers.ValidationError(
                "Departure time must be ISO 8601 with a timezone offset, "
                "e.g. 2026-12-07T08:00:00-07:00."
            )
        now = datetime.now(UTC)
        if value < now - PAST_GRACE:
            raise serializers.ValidationError("Departure time is in the past.")
        if value > horizon_end(now):
            raise serializers.ValidationError(
                "Departure is beyond the ~16-day weather forecast horizon."
            )
        return value

    def validate_load_weight_lb(self, value: float) -> float:
        if value <= 0:
            raise serializers.ValidationError("Load weight must be greater than 0 lb.")
        if value > MAX_LOAD_LB:
            raise serializers.ValidationError(f"Load weight must be at most {MAX_LOAD_LB:,} lb.")
        return value

    def validate_interval_miles(self, value: Any) -> int:
        return int(value)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        o, d = attrs["origin"], attrs["destination"]
        if haversine_miles(LatLon(o["lat"], o["lon"]), LatLon(d["lat"], d["lon"])) < 1:
            raise serializers.ValidationError(
                {"destination": "Origin and destination are the same place."}
            )
        return attrs


class CorridorSerializer(serializers.Serializer):
    plan_id = serializers.RegexField(r"^[0-9a-f]{32}$")


class GeocodeSerializer(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=120, trim_whitespace=True)
