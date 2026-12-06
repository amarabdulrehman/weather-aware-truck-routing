import { describe, expect, it } from "vitest";

import type { CorridorResponse } from "../types/api";
import {
  convertWeightField,
  defaultDepartureLocal,
  formatDuration,
  formatLocalTime,
  formatMiles,
  kgToLb,
  lbToKg,
  localInputToIso,
  toLocalInputValue,
} from "./format";
import {
  FrameCache,
  HEATMAP_INTENSITY,
  LOW_WEIGHT,
  heatmapRadiusExpression,
  hourTime,
  pxPerMile,
  weightForLevel,
} from "./frames";
import { createHeatmapStore } from "./hourStore";
import { RISK_ORDER, levelColorExpression, riskKeyFromScore } from "./risk";

describe("format", () => {
  it("formats durations", () => {
    expect(formatDuration(59 * 60)).toBe("59 min");
    expect(formatDuration(3600)).toBe("1 h");
    expect(formatDuration(3600 * 9 + 60 * 5)).toBe("9 h 5 min");
  });

  it("formats miles", () => {
    expect(formatMiles(1234.4)).toBe("1,234 mi");
  });

  it("converts weight both ways", () => {
    expect(kgToLb(1000)).toBeCloseTo(2204.62, 2);
    expect(lbToKg(kgToLb(18000))).toBeCloseTo(18000, 6);
  });

  it("round-trips the weight field lb → kg → lb without drift", () => {
    const kg = convertWeightField("36000", "kg", null)!;
    expect(kg.shown).toBe("16329");
    expect(convertWeightField(kg.shown, "lb", kg)!.shown).toBe("36000");
    // If the user edited the kg value, convert what they typed.
    expect(convertWeightField("16000", "lb", kg)!.shown).toBe("35274");
    expect(convertWeightField("", "kg", null)).toBeNull();
  });

  it("formats local time in a given zone", () => {
    expect(formatLocalTime("2026-12-08T21:00:00Z", "America/Denver")).toBe("Tue 14:00");
  });

  it("defaults departure to one hour ahead and round-trips through ISO", () => {
    const now = new Date(2026, 11, 7, 8, 30, 45);
    const v = defaultDepartureLocal(now);
    expect(v).toBe("2026-12-07T09:30");
    expect(new Date(localInputToIso(v)).getTime()).toBe(new Date(2026, 11, 7, 9, 30).getTime());
    expect(toLocalInputValue(new Date(2026, 0, 2, 3, 4))).toBe("2026-01-02T03:04");
    expect(() => localInputToIso("nope")).toThrow();
  });
});

describe("risk", () => {
  it("maps scores to keys", () => {
    expect(RISK_ORDER.map((_, i) => riskKeyFromScore(i))).toEqual(RISK_ORDER);
    expect(riskKeyFromScore(9)).toBe("no_travel");
    expect(riskKeyFromScore(-1)).toBe("low");
  });

  it("builds a match expression covering every level", () => {
    const expr = levelColorExpression();
    expect(expr[0]).toBe("match");
    expect(expr).toHaveLength(2 + RISK_ORDER.length * 2 + 1);
  });
});

function corridor(): CorridorResponse {
  // 2 points × 3 hours; point 1 has no data at hour 2.
  return {
    start_utc: "2026-12-07T15:00:00Z",
    hours: 3,
    cell_miles: 12,
    mid_lat: 40,
    points: [-100, 40, -99, 41],
    risk: [0, 2, 4, 3, 1, -1],
    wind_level: [0, 1, 4, 0, 0, -1],
    rain_level: [0, 2, 0, 3, 1, -1],
    snow_level: [0, 0, 0, 0, 0, -1],
    wind: [5, 30, 60, 10, 12, 0],
    gust: [9, 40, 70, 15, 20, 0],
    rain: [0, 0.3, 0, 0.6, 0.1, 0],
    snow: [0, 0, 0, 0, 0, 0],
  };
}

describe("FrameCache", () => {
  it("builds the right frame per hour and mode", () => {
    const fc = new FrameCache(corridor());
    expect(fc.n).toBe(2);
    const h1 = fc.frame(1, "risk");
    expect(h1.features.map((f) => f.properties.level)).toEqual([4, 3]);
    expect(h1.features[0]!.geometry.coordinates).toEqual([-100, 40]);
    expect(h1.features[1]!.properties.rain).toBe(0.6);
    expect(fc.frame(1, "wind").features.map((f) => f.properties.level)).toEqual([4, 0]);
  });

  it("skips missing data and memoises", () => {
    const fc = new FrameCache(corridor());
    const h2 = fc.frame(2, "risk");
    expect(h2.features).toHaveLength(1);
    expect(fc.frame(2, "risk")).toBe(h2);
    expect(fc.coverage(2)).toBe(0.5);
    expect(fc.coverage(0)).toBe(1);
  });

  it("weights", () => {
    expect(weightForLevel(0)).toBe(LOW_WEIGHT);
    expect(weightForLevel(4)).toBe(1);
    expect(hourTime("2026-12-07T15:00:00Z", 2).toISOString()).toBe("2026-12-07T17:00:00.000Z");
  });
});

describe("heatmap store", () => {
  it("notifies only on change", () => {
    const s = createHeatmapStore({ hour: 0, mode: "risk", visible: true });
    const seen: number[] = [];
    const unsub = s.subscribe((st) => seen.push(st.hour));
    s.set({ hour: 0 });
    s.set({ hour: 3 });
    s.set({ hour: 3 });
    unsub();
    s.set({ hour: 4 });
    expect(seen).toEqual([3]);
    expect(s.get().hour).toBe(4);
  });
});

describe("heatmap calibration", () => {
  it("uniform lattice density equals weight", () => {
    // Numerically sum MapLibre's kernel over a lattice with r = 2s.
    const s = 10;
    const r = 2 * s;
    let sum = 0;
    for (let i = -20; i <= 20; i++)
      for (let j = -20; j <= 20; j++) {
        const d2 = (i * s) ** 2 + (j * s) ** 2;
        sum += 0.3989422804014327 * Math.exp((-4.5 * d2) / (r * r));
      }
    expect(sum * HEATMAP_INTENSITY).toBeCloseTo(1, 1);
  });

  it("radius scales with zoom and cell size", () => {
    const expr = heatmapRadiusExpression(12, 40) as number[];
    const r0 = expr[4]!;
    expect(r0).toBeCloseTo(2 * 12 * pxPerMile(0, 40), 6);
    expect(expr[6]).toBeCloseTo(r0 * 4096, 3);
    expect(pxPerMile(6, 0)).toBeCloseTo((512 * 64) / 24901.46, 6);
  });
});
