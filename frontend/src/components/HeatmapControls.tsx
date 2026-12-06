import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { formatLocalTime } from "../lib/format";
import { HEATMAP_MODES, hourTime } from "../lib/frames";
import type { HeatmapStore } from "../lib/hourStore";

interface Props {
  store: HeatmapStore;
  startUtc: string;
  hours: number;
  /** Last forecast hour the weather API covers; later hours have no data. */
  horizonUtc: string;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

const PLAY_FPS = 4;

export function HeatmapControls({
  store,
  startUtc,
  hours,
  horizonUtc,
  loading,
  error,
  onRetry,
}: Props) {
  const state = useSyncExternalStore(store.subscribe, store.get);
  const [playing, setPlaying] = useState(false);
  const timer = useRef<number>(undefined);
  const max = Math.max(0, hours - 1);

  useEffect(() => {
    if (!playing) return;
    timer.current = window.setInterval(() => {
      const h = store.get().hour;
      store.set({ hour: h >= max ? 0 : h + 1 });
    }, 1000 / PLAY_FPS);
    return () => window.clearInterval(timer.current);
  }, [playing, max, store]);

  const t = hourTime(startUtc, state.hour);
  const disabled = loading || !!error;
  const beyondHorizon = t.getTime() > new Date(horizonUtc).getTime();

  return (
    <div className="pointer-events-auto md:rounded-xl md:border md:border-slate-200 md:bg-white/95 md:p-3 md:shadow-lg md:backdrop-blur">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            disabled={disabled}
            aria-label={playing ? "Pause forecast animation" : "Play forecast animation"}
            className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-900 text-white disabled:bg-slate-400"
          >
            {playing ? (
              <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="currentColor" aria-hidden>
                <rect x="3" y="2" width="3.5" height="12" rx="1" />
                <rect x="9.5" y="2" width="3.5" height="12" rx="1" />
              </svg>
            ) : (
              <svg
                viewBox="0 0 16 16"
                className="ml-0.5 h-3.5 w-3.5"
                fill="currentColor"
                aria-hidden
              >
                <path d="M4 2.5v11a.5.5 0 0 0 .77.42l8.5-5.5a.5.5 0 0 0 0-.84l-8.5-5.5A.5.5 0 0 0 4 2.5Z" />
              </svg>
            )}
          </button>
          <div className="leading-tight">
            <div className="text-sm font-semibold tabular-nums text-slate-900">
              +{state.hour}h · {formatLocalTime(t)}
            </div>
            <div
              className={`text-[11px] ${beyondHorizon ? "font-medium text-amber-800" : "text-slate-500"}`}
            >
              {loading
                ? "Loading 49-hour forecast…"
                : beyondHorizon
                  ? "Beyond the forecast horizon: no data"
                  : "Corridor forecast at this clock time"}
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div
            className="flex rounded-lg bg-slate-100 p-0.5"
            role="group"
            aria-label="Heatmap layer"
          >
            {HEATMAP_MODES.map((m) => (
              <button
                key={m.id}
                type="button"
                aria-pressed={state.mode === m.id}
                onClick={() => store.set({ mode: m.id })}
                className={`rounded-md px-2 py-1 text-xs font-medium ${state.mode === m.id ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
              >
                {m.label}
              </button>
            ))}
          </div>
          <label className="flex cursor-pointer items-center gap-1 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={state.visible}
              onChange={(e) => store.set({ visible: e.target.checked })}
              className="accent-slate-900"
            />
            Show
          </label>
        </div>
      </div>
      {error ? (
        <div className="mt-2 flex items-center justify-between text-xs text-red-800">
          <span>{error}</span>
          <button type="button" onClick={onRetry} className="font-semibold underline">
            Retry
          </button>
        </div>
      ) : (
        <input
          type="range"
          min={0}
          max={max}
          step={1}
          value={state.hour}
          disabled={disabled}
          aria-label="Forecast hour offset from departure"
          aria-valuetext={`plus ${state.hour} hours, ${formatLocalTime(t)}`}
          onChange={(e) => {
            setPlaying(false);
            store.set({ hour: Number(e.target.value) });
          }}
          className="mt-2 w-full accent-slate-900"
        />
      )}
      <p className="mt-1 text-[10px] leading-snug text-slate-500">
        The heatmap shows forecast conditions across the corridor at the selected clock time. The
        lettered dots show where each route&apos;s truck is at that time, coloured by the route risk
        there. Route checkpoints use each checkpoint&apos;s own ETA.
      </p>
    </div>
  );
}
