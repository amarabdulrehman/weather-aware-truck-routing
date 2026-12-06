import { useMutation, useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api/client";
import { HeatmapControls } from "./components/HeatmapControls";
import { Legend } from "./components/Legend";
import { PlanForm } from "./components/PlanForm";
import { RouteResults } from "./components/RouteCards";
import { EmptyState, ErrorPanel, PlanProgress } from "./components/StatusPanels";
import { TripSummary } from "./components/TripSummary";
import { heatmapStore } from "./lib/hourStore";
import type { FitRequest } from "./map/TripMap";
import type { PlanInput } from "./types/api";

// MapLibre is the heaviest dependency: load it after the panel renders.
const TripMap = lazy(() => import("./map/TripMap"));

function useServerWake() {
  const [slow, setSlow] = useState(false);
  const health = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.health(signal),
    retry: 6,
    retryDelay: 2000,
    staleTime: Infinity,
  });
  useEffect(() => {
    const t = window.setTimeout(() => setSlow(true), 2500);
    return () => window.clearTimeout(t);
  }, []);
  return health.isPending && slow;
}

export default function App() {
  const [lastInput, setLastInput] = useState<PlanInput | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [fit, setFit] = useState<FitRequest | null>(null);
  const [editing, setEditing] = useState(false);
  const waking = useServerWake();
  const resultsRef = useRef<HTMLDivElement>(null);

  const planMut = useMutation({
    mutationFn: api.plan,
    onSuccess: (p) => {
      setSelectedId(p.recommended_route_id);
      setFit({ target: "all", nonce: Date.now() });
      heatmapStore.set({ hour: 0 });
      // On phones the results sit below the form: bring them into view.
      if (window.matchMedia("(max-width: 767px)").matches) {
        requestAnimationFrame(() =>
          resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
        );
      }
    },
  });
  const plan = planMut.data;
  // Show the full form until a plan is requested; then a summary, unless editing or failed.
  const showForm = !lastInput || editing || planMut.isError;

  const corridor = useQuery({
    queryKey: ["corridor", plan?.plan_id],
    queryFn: ({ signal }) => api.corridor(plan!.plan_id, signal),
    enabled: !!plan,
    staleTime: Infinity,
    retry: 1,
  });

  const submit = useCallback(
    (input: PlanInput) => {
      setLastInput(input);
      setEditing(false);
      planMut.mutate(input);
    },
    [planMut],
  );

  const selectRoute = useCallback((id: string) => {
    setSelectedId(id);
    setFit({ target: id, nonce: Date.now() });
  }, []);

  return (
    <div className="flex h-dvh flex-col bg-slate-50 md:flex-row">
      <aside className="order-2 flex min-h-0 flex-1 flex-col border-slate-200 md:order-1 md:w-[380px] md:flex-none md:border-r">
        <header className="flex items-center gap-2.5 border-b border-slate-200 bg-white px-4 py-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-900 text-white">
            <svg
              viewBox="0 0 24 24"
              className="h-5 w-5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              aria-hidden
            >
              <path d="M2 6h11v9H2zM13 9h4l3 3v3h-7z" strokeLinejoin="round" />
              <circle cx="6" cy="17" r="1.8" fill="currentColor" stroke="none" />
              <circle cx="17" cy="17" r="1.8" fill="currentColor" stroke="none" />
            </svg>
          </span>
          <div className="min-w-0">
            <h1 className="text-base font-bold leading-tight text-slate-900">
              Weather-Aware Truck Routing
            </h1>
            <p className="text-xs text-slate-500">
              The safest of 3 truck routes, by weather, load and drive time.
            </p>
          </div>
        </header>
        <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
          {waking && (
            <p
              role="status"
              className="rounded-lg bg-sky-50 px-3 py-2 text-xs text-sky-900 ring-1 ring-sky-200"
            >
              Waking up the server (free hosting sleeps when idle)… this can take ~30 s.
            </p>
          )}
          {/* The form stays mounted (keeps what was typed) and folds into a summary once planned. */}
          <div className={showForm ? "" : "hidden"}>
            {editing && plan && (
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Edit trip
                </h2>
                <button
                  type="button"
                  onClick={() => setEditing(false)}
                  className="text-xs font-semibold text-sky-700 hover:text-sky-900"
                >
                  Cancel
                </button>
              </div>
            )}
            <PlanForm pending={planMut.isPending} onSubmit={submit} />
          </div>
          {/* Scroll target: the trip recap and its results come into view together. */}
          <div ref={resultsRef} className="scroll-mt-2 space-y-4">
            {!showForm && lastInput && (
              <TripSummary input={lastInput} onEdit={() => setEditing(true)} />
            )}
            <div className={showForm ? "border-t border-slate-200 pt-4" : ""}>
              {planMut.isPending && lastInput ? (
                <PlanProgress input={lastInput} />
              ) : planMut.isError ? (
                <ErrorPanel
                  message={planMut.error.message}
                  onRetry={() => lastInput && submit(lastInput)}
                />
              ) : plan && selectedId ? (
                <RouteResults
                  plan={plan}
                  selectedId={selectedId}
                  onSelect={selectRoute}
                  onHover={setHoveredId}
                />
              ) : (
                <EmptyState />
              )}
            </div>
          </div>
        </div>
      </aside>

      <main className="order-1 flex shrink-0 flex-col md:relative md:order-2 md:flex-1">
        <div className="relative h-[42dvh] md:h-auto md:flex-1">
          <Suspense
            fallback={<div className="h-full w-full animate-pulse bg-slate-200" aria-hidden />}
          >
            <TripMap
              plan={plan}
              corridor={corridor.data}
              store={heatmapStore}
              selectedId={selectedId}
              hoveredId={hoveredId}
              fit={fit}
              onSelectRoute={setSelectedId}
              onHoverRoute={setHoveredId}
            />
          </Suspense>
          <div className="pointer-events-none absolute right-2 top-2 hidden sm:block">
            <Legend />
          </div>
        </div>
        {plan && (
          // Mobile: a strip under the map so it never hides the route.
          // Desktop: a floating card over the map.
          <div className="border-b border-slate-200 bg-white p-2 md:pointer-events-none md:absolute md:bottom-8 md:left-4 md:w-[460px] md:border-0 md:bg-transparent md:p-0">
            <HeatmapControls
              store={heatmapStore}
              startUtc={corridor.data?.start_utc ?? plan.routes[0]?.depart_utc ?? ""}
              hours={corridor.data?.hours ?? 49}
              horizonUtc={plan.forecast_horizon_utc}
              loading={corridor.isPending}
              error={corridor.isError ? corridor.error.message : null}
              onRetry={() => corridor.refetch()}
            />
          </div>
        )}
      </main>
    </div>
  );
}
