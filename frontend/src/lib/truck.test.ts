import { describe, expect, it } from "vitest";

import type { Checkpoint, RoutePlan } from "../types/api";
import { buildTrack, mileAt, pointAtMile, truckAt, trucksGeoJSON } from "./truck";

const T0 = Date.parse("2026-12-07T15:00:00Z");
const H = 3600_000;

function cp(mile: number, etaMs: number): Checkpoint {
  return {
    mile,
    lat: 0,
    lon: 0,
    eta_utc: new Date(etaMs).toISOString(),
    wind_mph: 0,
    gust_mph: 0,
    rain_in_hr: 0,
    snow_in_hr: 0,
    level: "low",
    level_score: 0,
    reasons: [],
  };
}

// A straight line along the equator. Haversine says ~69 mi, the provider says 100 mi,
// so positions must come from the scaled distance (as on the backend).
function route(): RoutePlan {
  return {
    id: "a",
    label: "A",
    provider: "test",
    via_generated: false,
    geometry: {
      type: "LineString",
      coordinates: [
        [0, 0],
        [0.5, 0],
        [1, 0],
      ],
    },
    segments: [
      { from_mile: 0, to_mile: 50, level: "low", coordinates: [] },
      { from_mile: 50, to_mile: 100, level: "severe", coordinates: [] },
    ],
    distance_miles: 100,
    duration_s: 4 * 3600,
    depart_utc: new Date(T0).toISOString(),
    arrive_utc: new Date(T0 + 4 * H).toISOString(),
    eta_method: "provider_progress",
    risk_miles: { low: 50, moderate: 0, high: 0, severe: 50, no_travel: 0 },
    average_risk: 1.5,
    // Uneven speed: 50 mi in the first hour, then 50 mi over 3 hours.
    checkpoints: [cp(0, T0), cp(50, T0 + H), cp(100, T0 + 4 * H)],
  };
}

describe("truck position", () => {
  const tr = buildTrack(route());

  it("scales geometry miles to the provider distance", () => {
    expect(tr.cumMiles.at(-1)).toBeCloseTo(100, 6);
    expect(pointAtMile(tr, 50)[0]).toBeCloseTo(0.5, 6);
    expect(pointAtMile(tr, 25)[0]).toBeCloseTo(0.25, 6);
  });

  it("follows checkpoint ETAs, not a constant speed", () => {
    expect(mileAt(tr, T0 + 0.5 * H)).toEqual({ mile: 25, status: "driving" });
    expect(mileAt(tr, T0 + 2.5 * H).mile).toBeCloseTo(75, 6);
  });

  it("waits at the origin before departure and stays at the destination after arrival", () => {
    expect(mileAt(tr, T0 - H)).toEqual({ mile: 0, status: "waiting" });
    expect(mileAt(tr, T0).status).toBe("driving");
    expect(mileAt(tr, T0 + 10 * H)).toEqual({ mile: 100, status: "arrived" });
    expect(truckAt(tr, T0 + 10 * H).coord).toEqual([1, 0]);
  });

  it("takes the colour of the route segment it is on", () => {
    expect(truckAt(tr, T0 + 0.5 * H).level).toBe("low");
    expect(truckAt(tr, T0 + 2 * H).level).toBe("severe");
    expect(truckAt(tr, T0 + 10 * H).level).toBe("severe"); // at the very end
  });

  it("builds one feature per route", () => {
    const fc = trucksGeoJSON([tr], T0 + H);
    expect(fc.features).toHaveLength(1);
    expect(fc.features[0]!.properties).toMatchObject({ route_id: "a", label: "A", mile: 50 });
  });
});
