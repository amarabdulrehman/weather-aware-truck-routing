import "maplibre-gl/dist/maplibre-gl.css";

import type { GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Map, {
  Layer,
  Marker,
  NavigationControl,
  Popup,
  Source,
  type MapRef,
} from "react-map-gl/maplibre";

import { formatLocalDateTime, formatLocalTime } from "../lib/format";
import { FrameCache, HEATMAP_INTENSITY, heatmapRadiusExpression, hourTime } from "../lib/frames";
import { boundsOf } from "../lib/geo";
import type { HeatmapStore } from "../lib/hourStore";
import {
  RISK_COLOR,
  RISK_LABEL,
  RISK_ORDER,
  levelColorExpression,
  riskKeyFromScore,
} from "../lib/risk";
import { buildTrack, truckAt, trucksGeoJSON, type TruckStatus } from "../lib/truck";
import type { Checkpoint, CorridorResponse, PlanResponse, RiskKey } from "../types/api";

const MAP_STYLE = "https://tiles.openfreemap.org/styles/positron";
const INITIAL_VIEW = { longitude: -98.5, latitude: 39.5, zoom: 3.4 };
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
const LEVEL_NUM_COLOR = [
  "match",
  ["get", "level"],
  ...RISK_ORDER.flatMap((k, i) => [i, RISK_COLOR[k]]),
  "#888888",
];

export interface FitRequest {
  target: string; // route id or "all"
  nonce: number;
}

interface Props {
  plan?: PlanResponse;
  corridor?: CorridorResponse;
  store: HeatmapStore;
  selectedId: string | null;
  hoveredId: string | null;
  fit: FitRequest | null;
  onSelectRoute: (id: string) => void;
  onHoverRoute: (id: string | null) => void;
}

type HoverInfo =
  | { kind: "checkpoint"; lng: number; lat: number; routeLabel: string; cp: Checkpoint }
  | {
      kind: "truck";
      lng: number;
      lat: number;
      routeLabel: string;
      mile: number;
      level: RiskKey;
      status: TruckStatus;
      at: Date;
    }
  | {
      kind: "grid";
      lng: number;
      lat: number;
      level: number;
      wind: number;
      gust: number;
      rain: number;
      snow: number;
    };

export default function TripMap({
  plan,
  corridor,
  store,
  selectedId,
  hoveredId,
  fit,
  onSelectRoute,
  onHoverRoute,
}: Props) {
  const mapRef = useRef<MapRef>(null);
  const [loaded, setLoaded] = useState(false);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const [pinned, setPinned] = useState<HoverInfo | null>(null);

  // ---------------------------------------------------------------- route data (changes per plan)
  const segments = useMemo<GeoJSON.FeatureCollection>(() => {
    if (!plan) return EMPTY;
    return {
      type: "FeatureCollection",
      features: plan.routes.flatMap((r) =>
        r.segments.map((s) => ({
          type: "Feature" as const,
          properties: { route_id: r.id, level: s.level },
          geometry: { type: "LineString" as const, coordinates: s.coordinates },
        })),
      ),
    };
  }, [plan]);

  const routeLines = useMemo<GeoJSON.FeatureCollection>(() => {
    if (!plan) return EMPTY;
    return {
      type: "FeatureCollection",
      features: plan.routes.map((r) => ({
        type: "Feature" as const,
        properties: { route_id: r.id, label: r.label },
        geometry: r.geometry,
      })),
    };
  }, [plan]);

  const checkpoints = useMemo<GeoJSON.FeatureCollection>(() => {
    if (!plan) return EMPTY;
    return {
      type: "FeatureCollection",
      features: plan.routes.flatMap((r) =>
        r.checkpoints.map((c, i) => ({
          type: "Feature" as const,
          properties: { route_id: r.id, idx: i, level: c.level },
          geometry: { type: "Point" as const, coordinates: [c.lon, c.lat] },
        })),
      ),
    };
  }, [plan]);

  // One track per route: lets the slider place each truck where it would be at that hour.
  const tracks = useMemo(() => (plan?.routes ?? []).map(buildTrack), [plan]);
  // The slider's clock: corridor start, i.e. departure rounded to the nearest hour.
  const clockStartMs = useMemo(() => {
    if (corridor) return Date.parse(corridor.start_utc);
    const dep = plan?.routes[0]?.depart_utc;
    return dep ? Math.round(Date.parse(dep) / 3_600_000) * 3_600_000 : 0;
  }, [corridor, plan]);

  const routeById = useMemo(
    () => Object.fromEntries((plan?.routes ?? []).map((r) => [r.id, r])),
    [plan],
  );

  // ---------------------------------------------------------------- emphasis (cheap paint updates)
  const emph = selectedId ?? "";
  const hov = hoveredId ?? "";
  const isSel = ["==", ["get", "route_id"], emph];
  const isHov = ["==", ["get", "route_id"], hov];

  const casingPaint = useMemo(
    () => ({
      "line-color": "#0f172a",
      "line-width": ["case", isSel, 10, isHov, 8, 5.5],
      "line-opacity": ["case", isSel, 0.9, isHov, 0.6, 0.35],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph, hov],
  );
  const riskPaint = useMemo(
    () => ({
      "line-color": levelColorExpression(),
      "line-width": ["case", isSel, 6.5, isHov, 5, 3.5],
      "line-opacity": ["case", isSel, 1, isHov, 0.9, 0.6],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph, hov],
  );
  const sortLayout = useMemo(
    () => ({
      "line-join": "round",
      "line-cap": "round",
      "line-sort-key": ["case", isSel, 3, isHov, 2, 1],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph, hov],
  );
  const checkpointPaint = useMemo(
    () => ({
      "circle-color": levelColorExpression(),
      "circle-radius": ["case", isSel, 6, 3.5],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": ["case", isSel, 2, 1],
      "circle-opacity": ["case", isSel, 1, 0.7],
      "circle-stroke-opacity": ["case", isSel, 1, 0.7],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph],
  );
  const checkpointLayout = useMemo(
    () => ({ "circle-sort-key": ["case", isSel, 2, 1] }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph],
  );
  const truckPaint = useMemo(
    () => ({
      "circle-color": levelColorExpression(),
      "circle-radius": ["case", isSel, 11, 8.5],
      "circle-stroke-color": "#0f172a",
      "circle-stroke-width": ["case", isSel, 3, 2],
      "circle-opacity": ["case", ["==", ["get", "status"], "arrived"], 0.55, 1],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph],
  );
  const truckSortLayout = useMemo(
    () => ({ "circle-sort-key": ["case", isSel, 2, 1] }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph],
  );
  const truckLabelLayout = useMemo(
    () => ({
      "text-field": ["get", "label"],
      "text-font": ["Noto Sans Bold"],
      "text-size": ["case", isSel, 12, 10],
      "text-allow-overlap": true,
      "text-ignore-placement": true,
      "symbol-sort-key": ["case", isSel, 2, 1],
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [emph],
  );

  // ---------------------------------------------------------------- fit bounds
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded || !plan || !fit) return;
    const routes =
      fit.target === "all" ? plan.routes : plan.routes.filter((r) => r.id === fit.target);
    const b = boundsOf(routes.map((r) => r.geometry.coordinates));
    if (!b) return;
    const narrow = map.getContainer().clientWidth < 640;
    map.fitBounds(b, {
      padding: narrow
        ? { top: 40, bottom: 40, left: 30, right: 30 }
        : { top: 70, bottom: 150, left: 70, right: 70 },
      duration: 700,
      maxZoom: 10,
    });
  }, [fit, loaded, plan]);

  // ---------------------------------------------------------------- heatmap frames (imperative)
  const frames = useMemo(() => (corridor ? new FrameCache(corridor) : null), [corridor]);

  // Build all 49 frames for the active layer in idle time (no jank on first scrub).
  const [warmMode, setWarmMode] = useState(store.get().mode);
  useEffect(() => store.subscribe((s) => setWarmMode(s.mode)), [store]);
  useEffect(() => frames?.warm(warmMode), [frames, warmMode]);

  useEffect(() => {
    const map = mapRef.current?.getMap();
    if (!map || !loaded) return;
    let raf = 0;
    const apply = () => {
      raf = 0;
      const s = store.get();
      const heat = map.getSource("corridor") as GeoJSONSource | undefined;
      heat?.setData(frames && s.visible ? frames.frame(s.hour, s.mode) : EMPTY);
      const trucks = map.getSource("trucks") as GeoJSONSource | undefined;
      trucks?.setData(
        tracks.length ? trucksGeoJSON(tracks, clockStartMs + s.hour * 3_600_000) : EMPTY,
      );
    };
    apply();
    // Slider drags fire many events per frame: coalesce into one setData per animation frame.
    const unsub = store.subscribe(() => {
      if (!raf) raf = requestAnimationFrame(apply);
    });
    return () => {
      unsub();
      if (raf) cancelAnimationFrame(raf);
    };
  }, [frames, loaded, store, tracks, clockStartMs]);

  // ---------------------------------------------------------------- interaction
  const describe = useCallback(
    (e: MapLayerMouseEvent): HoverInfo | null => {
      const f = e.features?.[0];
      if (!f) return null;
      const p = f.properties as Record<string, unknown>;
      if (f.layer.id === "checkpoints") {
        const r = routeById[String(p.route_id)];
        const cp = r?.checkpoints[Number(p.idx)];
        if (!r || !cp) return null;
        return { kind: "checkpoint", lng: cp.lon, lat: cp.lat, routeLabel: r.label, cp };
      }
      if (f.layer.id === "trucks") {
        const tr = tracks.find((t) => t.routeId === String(p.route_id));
        if (!tr) return null;
        const at = new Date(clockStartMs + store.get().hour * 3_600_000);
        const s = truckAt(tr, at.getTime());
        return {
          kind: "truck",
          lng: s.coord[0],
          lat: s.coord[1],
          routeLabel: tr.label,
          mile: s.mile,
          level: s.level,
          status: s.status,
          at,
        };
      }
      if (f.layer.id === "corridor-points" && f.geometry.type === "Point") {
        const [lng, lat] = f.geometry.coordinates as [number, number];
        return {
          kind: "grid",
          lng,
          lat,
          level: Number(p.level),
          wind: Number(p.wind),
          gust: Number(p.gust),
          rain: Number(p.rain),
          snow: Number(p.snow),
        };
      }
      return null;
    },
    [routeById, tracks, clockStartMs, store],
  );

  const onMouseMove = useCallback(
    (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      const map = mapRef.current?.getMap();
      if (map) map.getCanvas().style.cursor = f ? "pointer" : "";
      if (f?.layer.id === "route-hit") {
        onHoverRoute(String(f.properties?.route_id));
        setHover(null);
        return;
      }
      onHoverRoute(null);
      setHover(describe(e));
    },
    [describe, onHoverRoute],
  );

  const onClick = useCallback(
    (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      if (f?.layer.id === "route-hit") {
        onSelectRoute(String(f.properties?.route_id));
        return;
      }
      setPinned(describe(e));
    },
    [describe, onSelectRoute],
  );

  const popup = pinned ?? hover;
  const origin = plan?.routes[0]?.geometry.coordinates[0];
  const dest = plan?.routes[0]?.geometry.coordinates.at(-1);
  const startUtc = corridor?.start_utc;

  return (
    <Map
      ref={mapRef}
      initialViewState={INITIAL_VIEW}
      mapStyle={MAP_STYLE}
      style={{ width: "100%", height: "100%" }}
      interactiveLayerIds={["trucks", "checkpoints", "route-hit", "corridor-points"]}
      onMouseMove={onMouseMove}
      onMouseLeave={() => {
        setHover(null);
        onHoverRoute(null);
      }}
      onClick={onClick}
      onLoad={() => setLoaded(true)}
      attributionControl={{ compact: true }}
      dragRotate={false}
      touchPitch={false}
    >
      <NavigationControl position="top-left" showCompass={false} />

      <Source id="corridor" type="geojson" data={EMPTY}>
        <Layer
          id="corridor-heat"
          type="heatmap"
          maxzoom={9}
          paint={{
            "heatmap-weight": ["get", "weight"],
            "heatmap-intensity": HEATMAP_INTENSITY,
            "heatmap-radius": (corridor
              ? heatmapRadiusExpression(corridor.cell_miles, corridor.mid_lat)
              : 20) as never,
            // Density ≈ level / 4 (see frames.ts calibration), so stops sit on the levels.
            "heatmap-color": [
              "interpolate",
              ["linear"],
              ["heatmap-density"],
              0,
              "rgba(26,158,119,0)",
              0.05,
              "rgba(26,158,119,0.22)",
              0.12,
              "rgba(26,158,119,0.42)",
              0.25,
              "rgba(242,193,46,0.6)",
              0.5,
              "rgba(238,122,26,0.68)",
              0.75,
              "rgba(201,37,44,0.75)",
              1,
              "rgba(63,17,89,0.82)",
            ],
            "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 6.5, 0.85, 8.5, 0],
          }}
        />
        <Layer
          id="corridor-points"
          type="circle"
          minzoom={6.5}
          paint={{
            "circle-color": LEVEL_NUM_COLOR as never,
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 6.5, 3, 10, 10],
            "circle-opacity": ["interpolate", ["linear"], ["zoom"], 6.5, 0, 8.5, 0.75],
            "circle-stroke-color": "#ffffff",
            "circle-stroke-width": 1,
            "circle-stroke-opacity": ["interpolate", ["linear"], ["zoom"], 6.5, 0, 8.5, 0.9],
          }}
        />
      </Source>

      <Source id="route-lines" type="geojson" data={routeLines}>
        <Layer
          id="route-hit"
          type="line"
          paint={{ "line-color": "#000", "line-opacity": 0, "line-width": 16 }}
        />
      </Source>
      <Source id="route-segments" type="geojson" data={segments}>
        <Layer
          id="route-casing"
          type="line"
          layout={sortLayout as never}
          paint={casingPaint as never}
        />
        <Layer
          id="route-risk"
          type="line"
          layout={sortLayout as never}
          paint={riskPaint as never}
        />
      </Source>
      <Source id="checkpoints" type="geojson" data={checkpoints}>
        <Layer
          id="checkpoints"
          type="circle"
          layout={checkpointLayout as never}
          paint={checkpointPaint as never}
        />
      </Source>
      <Source id="trucks" type="geojson" data={EMPTY}>
        <Layer
          id="trucks"
          type="circle"
          layout={truckSortLayout as never}
          paint={truckPaint as never}
        />
        <Layer
          id="truck-labels"
          type="symbol"
          layout={truckLabelLayout as never}
          paint={{ "text-color": "#ffffff", "text-halo-color": "#0f172a", "text-halo-width": 1.2 }}
        />
      </Source>

      {origin && (
        <Marker longitude={origin[0]} latitude={origin[1]} anchor="bottom">
          <Pin label="Start" title="Origin" color="#0f172a" />
        </Marker>
      )}
      {dest && (
        <Marker longitude={dest[0]} latitude={dest[1]} anchor="bottom">
          <Pin label="End" title="Destination" color="#0f172a" />
        </Marker>
      )}

      {popup && (
        <Popup
          longitude={popup.lng}
          latitude={popup.lat}
          closeButton={!!pinned}
          closeOnClick={false}
          onClose={() => setPinned(null)}
          maxWidth="280px"
          offset={10}
        >
          {popup.kind === "checkpoint" ? (
            <CheckpointTip routeLabel={popup.routeLabel} cp={popup.cp} />
          ) : popup.kind === "truck" ? (
            <TruckTip info={popup} />
          ) : (
            <GridTip info={popup} at={startUtc ? hourTime(startUtc, store.get().hour) : null} />
          )}
        </Popup>
      )}
    </Map>
  );
}

function Pin({ label, title, color }: { label: string; title: string; color: string }) {
  return (
    <div title={title} className="flex flex-col items-center">
      <div
        className="flex h-6 items-center justify-center rounded-full border-2 border-white px-2 text-[11px] font-bold text-white shadow-md"
        style={{ background: color }}
      >
        {label}
      </div>
      <div className="h-2 w-0.5" style={{ background: color }} />
    </div>
  );
}

function LevelChip({ level }: { level: RiskKey }) {
  return (
    <span
      className="rounded px-1.5 py-0.5 text-[11px] font-semibold"
      style={{
        background: RISK_COLOR[level],
        color: level === "moderate" || level === "high" ? "#1f2937" : "#fff",
      }}
    >
      {RISK_LABEL[level]}
    </span>
  );
}

function CheckpointTip({ routeLabel, cp }: { routeLabel: string; cp: Checkpoint }) {
  return (
    <div className="space-y-1 text-xs text-slate-800">
      <div className="flex items-center justify-between gap-3">
        <span className="font-semibold">
          Route {routeLabel} · Mile {Math.round(cp.mile)}
        </span>
        <LevelChip level={cp.level} />
      </div>
      <div className="text-slate-500">ETA {formatLocalDateTime(cp.eta_utc)}</div>
      <table className="w-full">
        <tbody>
          <tr>
            <td className="text-slate-500">Wind</td>
            <td className="text-right">
              {cp.wind_mph.toFixed(0)} mph{" "}
              <span className="text-slate-500">(gust {cp.gust_mph.toFixed(0)})</span>
            </td>
          </tr>
          <tr>
            <td className="text-slate-500">Rain</td>
            <td className="text-right">{cp.rain_in_hr.toFixed(2)} in/hr</td>
          </tr>
          <tr>
            <td className="text-slate-500">Snow</td>
            <td className="text-right">{cp.snow_in_hr.toFixed(2)} in/hr</td>
          </tr>
        </tbody>
      </table>
      <ul className="border-t border-slate-200 pt-1 text-slate-700">
        {cp.reasons.map((r) => (
          <li key={r}>{r}</li>
        ))}
      </ul>
    </div>
  );
}

function GridTip({ info, at }: { info: Extract<HoverInfo, { kind: "grid" }>; at: Date | null }) {
  return (
    <div className="space-y-1 text-xs text-slate-800">
      <div className="flex items-center justify-between gap-3">
        <span className="font-semibold">Forecast {at ? formatLocalTime(at) : ""}</span>
        <LevelChip level={riskKeyFromScore(info.level)} />
      </div>
      <div>
        Wind {info.wind.toFixed(0)} mph (gust {info.gust.toFixed(0)}) · Rain {info.rain.toFixed(2)}{" "}
        in/hr · Snow {info.snow.toFixed(2)} in/hr
      </div>
    </div>
  );
}

const STATUS_TEXT: Record<TruckStatus, string> = {
  waiting: "not departed yet",
  driving: "on the road",
  arrived: "arrived",
};

function TruckTip({ info }: { info: Extract<HoverInfo, { kind: "truck" }> }) {
  return (
    <div className="space-y-1 text-xs text-slate-800">
      <div className="flex items-center justify-between gap-3">
        <span className="font-semibold">
          Route {info.routeLabel} truck · {formatLocalTime(info.at)}
        </span>
        <LevelChip level={info.level} />
      </div>
      <div className="text-slate-500">
        Mile {Math.round(info.mile)}, {STATUS_TEXT[info.status]}. Colour = route risk here, from the
        forecast at the truck&apos;s ETA.
      </div>
    </div>
  );
}
