import type { CorridorResponse } from "../types/api";

export type HeatmapMode = "risk" | "wind" | "rain" | "snow";

export const HEATMAP_MODES: { id: HeatmapMode; label: string }[] = [
  { id: "risk", label: "Overall" },
  { id: "wind", label: "Wind" },
  { id: "rain", label: "Rain" },
  { id: "snow", label: "Snow" },
];

const LEVEL_FIELD: Record<HeatmapMode, keyof CorridorResponse> = {
  risk: "risk",
  wind: "wind_level",
  rain: "rain_level",
  snow: "snow_level",
};

export interface PointProps {
  level: number; // 0–4
  weight: number; // heatmap weight 0–1
  wind: number;
  gust: number;
  rain: number;
  snow: number;
}

export type FrameCollection = GeoJSON.FeatureCollection<GeoJSON.Point, PointProps>;

/** Low still gets a faint weight so calm, checked areas read as "green", not "no data". */
export const LOW_WEIGHT = 0.12;

export function weightForLevel(level: number): number {
  return level <= 0 ? LOW_WEIGHT : level / 4;
}

/**
 * Builds GeoJSON for one hour lazily and memoises it, so scrubbing back and forth
 * never rebuilds a frame. All 49 hours are already in memory; no network.
 */
export class FrameCache {
  private readonly cache = new Map<string, FrameCollection>();
  readonly n: number;

  constructor(private readonly data: CorridorResponse) {
    this.n = data.points.length / 2;
  }

  get hours(): number {
    return this.data.hours;
  }

  frame(hour: number, mode: HeatmapMode): FrameCollection {
    const key = `${mode}:${hour}`;
    const hit = this.cache.get(key);
    if (hit) return hit;
    const fc = this.build(hour, mode);
    this.cache.set(key, fc);
    return fc;
  }

  /**
   * Pre-build every hour for `mode` in idle time so the very first scrub is as
   * smooth as later ones. Returns a cancel function.
   */
  warm(mode: HeatmapMode): () => void {
    let hour = 0;
    let handle = 0;
    const hasIdle = typeof window.requestIdleCallback === "function"; // Safari < 18 lacks it
    const idle = (cb: () => void) =>
      hasIdle ? window.requestIdleCallback(cb, { timeout: 200 }) : window.setTimeout(cb, 16);
    const step = () => {
      const until = performance.now() + 8;
      while (hour < this.hours && performance.now() < until) this.frame(hour++, mode);
      if (hour < this.hours) handle = idle(step);
    };
    handle = idle(step);
    return () => {
      if (hasIdle) window.cancelIdleCallback(handle);
      else window.clearTimeout(handle);
    };
  }

  /** Fraction of points with forecast data at this hour (0–1). */
  coverage(hour: number): number {
    const { risk } = this.data;
    let ok = 0;
    for (let i = 0; i < this.n; i++) if ((risk[hour * this.n + i] ?? -1) >= 0) ok++;
    return this.n ? ok / this.n : 0;
  }

  private build(hour: number, mode: HeatmapMode): FrameCollection {
    const d = this.data;
    const levels = d[LEVEL_FIELD[mode]] as number[];
    const features: GeoJSON.Feature<GeoJSON.Point, PointProps>[] = [];
    const base = hour * this.n;
    for (let i = 0; i < this.n; i++) {
      const k = base + i;
      const level = levels[k] ?? -1;
      if (level < 0) continue; // beyond forecast horizon: leave the area blank
      features.push({
        type: "Feature",
        geometry: { type: "Point", coordinates: [d.points[2 * i]!, d.points[2 * i + 1]!] },
        properties: {
          level,
          weight: weightForLevel(level),
          wind: d.wind[k] ?? 0,
          gust: d.gust[k] ?? 0,
          rain: d.rain[k] ?? 0,
          snow: d.snow[k] ?? 0,
        },
      });
    }
    return { type: "FeatureCollection", features };
  }
}

// ---------------------------------------------------------------- heatmap calibration
//
// MapLibre's heatmap kernel is weight × intensity × 0.3989 × exp(−4.5·(d/r)²). Summed over a
// uniform lattice with spacing s that gives density ≈ w × I × 0.2785 × (r/s)². With r = 2s and
// I = 0.9 the density equals the weight, so colour encodes the risk level (level / 4) rather
// than how many points overlap.

export const HEATMAP_INTENSITY = 0.9;
const RADIUS_PER_CELL = 2;
const EARTH_CIRCUMFERENCE_MI = 24901.46;
const TILE_SIZE = 512;

/** Screen pixels per mile at a zoom level and latitude (Web Mercator). */
export function pxPerMile(zoom: number, lat: number): number {
  return (TILE_SIZE * 2 ** zoom) / (EARTH_CIRCUMFERENCE_MI * Math.cos((lat * Math.PI) / 180));
}

/** heatmap-radius expression that keeps r = 2 × cell spacing at every zoom. */
export function heatmapRadiusExpression(cellMiles: number, midLat: number): unknown[] {
  const r0 = RADIUS_PER_CELL * cellMiles * pxPerMile(0, midLat);
  return ["interpolate", ["exponential", 2], ["zoom"], 0, r0, 12, r0 * 2 ** 12];
}

export function hourTime(startUtc: string, hour: number): Date {
  return new Date(new Date(startUtc).getTime() + hour * 3600 * 1000);
}
