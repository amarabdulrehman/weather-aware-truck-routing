// Mirrors the backend JSON contract (backend/api/planner.py).

export type RiskKey = "low" | "moderate" | "high" | "severe" | "no_travel";

export interface Place {
  label: string;
  lat: number;
  lon: number;
  provider?: string;
}

export interface PlanInput {
  origin: Place;
  destination: Place;
  depart_at: string; // ISO 8601 with offset
  load_weight_lb: number;
  interval_miles: 10 | 25 | 50;
}

export interface Checkpoint {
  mile: number;
  lat: number;
  lon: number;
  eta_utc: string;
  wind_mph: number;
  gust_mph: number;
  rain_in_hr: number;
  snow_in_hr: number;
  level: RiskKey;
  level_score: number;
  reasons: string[];
}

export interface Segment {
  from_mile: number;
  to_mile: number;
  level: RiskKey;
  coordinates: [number, number][];
}

export interface RoutePlan {
  id: string;
  label: string;
  provider: string;
  via_generated: boolean;
  geometry: { type: "LineString"; coordinates: [number, number][] };
  segments: Segment[];
  distance_miles: number;
  duration_s: number;
  depart_utc: string;
  arrive_utc: string;
  eta_method: "provider_progress" | "proportional";
  risk_miles: Record<RiskKey, number>;
  average_risk: number;
  checkpoints: Checkpoint[];
}

export interface PlanResponse {
  plan_id: string;
  routes: RoutePlan[];
  recommended_route_id: string;
  recommendation_explanation: string;
  deciding_factor: string | null;
  not_recommended: boolean;
  no_travel_checkpoints: { mile: number; eta_utc: string; reasons: string[] }[];
  warnings: string[];
  routing_provider: string;
  forecast_horizon_utc: string;
  timings_ms: Record<string, number>;
}

/** Column-oriented frames: value for point i at hour h is at index h * n + i. -1 = no data. */
export interface CorridorResponse {
  start_utc: string;
  hours: number;
  cell_miles: number; // lattice spacing of the corridor grid
  mid_lat: number;
  points: number[]; // flat [lon, lat, lon, lat, ...]
  risk: number[];
  wind_level: number[];
  rain_level: number[];
  snow_level: number[];
  wind: number[];
  gust: number[];
  rain: number[];
  snow: number[];
}
