import { useEffect, useState } from "react";

import { haversineMiles } from "../lib/geo";
import type { PlanInput } from "../types/api";

/** Stage indicator while /api/plan runs (one request, so stages are time-based estimates). */
export function PlanProgress({ input }: { input: PlanInput }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const start = performance.now();
    const t = window.setInterval(() => setElapsed(performance.now() - start), 200);
    return () => window.clearInterval(t);
  }, []);

  const roadMiles =
    haversineMiles(
      input.origin.lat,
      input.origin.lon,
      input.destination.lat,
      input.destination.lon,
    ) * 1.2;
  const checkpoints = Math.round((roadMiles / input.interval_miles + 2) * 3);
  const stage =
    elapsed < 1800
      ? "Finding 3 truck routes…"
      : elapsed < 3500
        ? `Checking weather at ~${checkpoints} checkpoints…`
        : "Scoring risk and ranking routes…";

  return (
    <div aria-live="polite" className="space-y-3">
      <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
        <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-slate-300 border-t-slate-900" />
        {stage}
      </div>
      {[0, 1, 2].map((i) => (
        <div key={i} className="animate-pulse rounded-xl border border-slate-200 bg-white p-3">
          <div className="flex items-center gap-2">
            <div className="h-7 w-7 rounded-md bg-slate-200" />
            <div className="h-3 w-40 rounded bg-slate-200" />
          </div>
          <div className="mt-3 h-2.5 rounded-full bg-slate-200" />
          <div className="mt-3 grid grid-cols-3 gap-2">
            <div className="h-9 rounded-lg bg-slate-100" />
            <div className="h-9 rounded-lg bg-slate-100" />
            <div className="h-9 rounded-lg bg-slate-100" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function ErrorPanel({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="rounded-xl border border-red-300 bg-red-50 p-3 text-sm">
      <p className="text-red-900">{message}</p>
      <button
        type="button"
        onClick={onRetry}
        className="mt-2 rounded-md bg-red-700 px-3 py-1 text-xs font-semibold text-white hover:bg-red-800"
      >
        Retry
      </button>
    </div>
  );
}

const STEPS = [
  ["Pick a trip and load", "Origin, destination, departure time and the truck's weight."],
  [
    "We check the weather on the way",
    "3 truck routes, a checkpoint every 10–50 mi, each at the hour the truck gets there.",
  ],
  [
    "Get the safest route",
    "Ranked by No-Travel, Severe and High miles, then drive time, with the reason why.",
  ],
] as const;

export function EmptyState() {
  return (
    <section aria-label="How it works" className="rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">How it works</h2>
      <ol className="mt-3 space-y-3">
        {STEPS.map(([title, text], i) => (
          <li key={title} className="flex gap-3">
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-slate-900 text-xs font-bold text-white">
              {i + 1}
            </span>
            <span>
              <span className="block text-sm font-semibold text-slate-900">{title}</span>
              <span className="block text-xs leading-relaxed text-slate-600">{text}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
