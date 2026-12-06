import type { RiskKey, RoutePlan } from "../types/api";
import { haversineMiles } from "./geo";

/**
 * Where each route's truck is at a given clock time, so the 0–48 h slider can show the
 * truck moving through the same forecast the heatmap is showing.
 *
 * Time → mile uses the checkpoint ETAs (the same ETAs the risk was computed at), so the
 * truck's colour is exactly the route's risk where it is at that moment.
 */

export type TruckStatus = "waiting" | "driving" | "arrived";

export interface TruckState {
  coord: [number, number]; // [lon, lat]
  mile: number;
  level: RiskKey;
  status: TruckStatus;
}

export interface TruckTrack {
  routeId: string;
  label: string;
  coords: [number, number][];
  cumMiles: number[]; // along `coords`, scaled to the route's distance
  etaMs: number[]; // checkpoint ETAs
  etaMiles: number[]; // checkpoint miles
  segments: { from: number; to: number; level: RiskKey }[];
}

export function buildTrack(route: RoutePlan): TruckTrack {
  const coords = route.geometry.coordinates;
  const cum = [0];
  for (let i = 1; i < coords.length; i++) {
    const [lon1, lat1] = coords[i - 1]!;
    const [lon2, lat2] = coords[i]!;
    cum.push(cum[i - 1]! + haversineMiles(lat1, lon1, lat2, lon2));
  }
  // Same rule as the backend: scale haversine miles to the provider's distance.
  const total = cum[cum.length - 1]!;
  const k = total > 0 ? route.distance_miles / total : 1;
  return {
    routeId: route.id,
    label: route.label,
    coords,
    cumMiles: cum.map((m) => m * k),
    etaMs: route.checkpoints.map((c) => Date.parse(c.eta_utc)),
    etaMiles: route.checkpoints.map((c) => c.mile),
    segments: route.segments.map((s) => ({ from: s.from_mile, to: s.to_mile, level: s.level })),
  };
}

/** Index i with a[i] <= x < a[i+1] (clamped to [0, a.length - 2]). */
function bracket(a: number[], x: number): number {
  let lo = 0;
  let hi = a.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (a[mid]! <= x) lo = mid;
    else hi = mid;
  }
  return lo;
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function mileAt(track: TruckTrack, tMs: number): { mile: number; status: TruckStatus } {
  const { etaMs, etaMiles } = track;
  const last = etaMs.length - 1;
  if (last < 0) return { mile: 0, status: "waiting" };
  if (tMs <= etaMs[0]!)
    return { mile: etaMiles[0]!, status: tMs < etaMs[0]! ? "waiting" : "driving" };
  if (tMs >= etaMs[last]!) return { mile: etaMiles[last]!, status: "arrived" };
  const i = bracket(etaMs, tMs);
  const span = etaMs[i + 1]! - etaMs[i]!;
  const f = span > 0 ? (tMs - etaMs[i]!) / span : 0;
  return { mile: lerp(etaMiles[i]!, etaMiles[i + 1]!, f), status: "driving" };
}

export function pointAtMile(track: TruckTrack, mile: number): [number, number] {
  const { coords, cumMiles } = track;
  if (coords.length === 1 || mile <= 0) return coords[0]!;
  if (mile >= cumMiles[cumMiles.length - 1]!) return coords[coords.length - 1]!;
  const i = bracket(cumMiles, mile);
  const seg = cumMiles[i + 1]! - cumMiles[i]!;
  const f = seg > 0 ? (mile - cumMiles[i]!) / seg : 0;
  const [x1, y1] = coords[i]!;
  const [x2, y2] = coords[i + 1]!;
  return [lerp(x1, x2, f), lerp(y1, y2, f)];
}

export function levelAtMile(track: TruckTrack, mile: number): RiskKey {
  const seg = track.segments.find((s) => mile >= s.from && mile < s.to);
  return seg?.level ?? track.segments[track.segments.length - 1]?.level ?? "low";
}

export function truckAt(track: TruckTrack, tMs: number): TruckState {
  const { mile, status } = mileAt(track, tMs);
  return { coord: pointAtMile(track, mile), mile, level: levelAtMile(track, mile), status };
}

export function trucksGeoJSON(
  tracks: TruckTrack[],
  tMs: number,
): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: tracks.map((tr) => {
      const s = truckAt(tr, tMs);
      return {
        type: "Feature",
        geometry: { type: "Point", coordinates: s.coord },
        properties: {
          route_id: tr.routeId,
          label: tr.label,
          level: s.level,
          mile: s.mile,
          status: s.status,
        },
      };
    }),
  };
}
