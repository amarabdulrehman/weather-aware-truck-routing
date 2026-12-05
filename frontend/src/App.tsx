import { useMutation, useQuery } from "@tanstack/react-query";
import { Suspense, lazy, useCallback, useEffect, useState } from "react";

import { api } from "./api/client";
import { HeatmapControls } from "./components/HeatmapControls";
import { Legend } from "./components/Legend";
import { PlanForm } from "./components/PlanForm";
import { RouteResults } from "./components/RouteCards";
import { EmptyState, ErrorPanel, PlanProgress } from "./components/StatusPanels";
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
  const waking = useServerWake();

  const planMut = useMutation({
    mutationFn: api.plan,
    onSuccess: (p) => {
      setSelectedId(p.recommended_route_id);
      setFit({ target: "all", nonce: Date.now() });
      heatmapStore.set({ hour: 0 });
    },
  });
  const plan = planMut.data;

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
        <header className="border-b border-slate-200 bg-white px-4 py-3">
          <h1 className="text-base font-bold text-slate-900">Weather-Aware Truck Routing</h1>
          <p className="text-xs text-slate-500">
            Safest of 3 truck routes by weather, load and drive time.
          </p>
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
          <PlanForm pending={planMut.isPending} onSubmit={submit} />
          <div className="border-t border-slate-200 pt-4">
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
      </aside>

      <main className="relative order-1 h-[45dvh] shrink-0 md:order-2 md:h-auto md:flex-1">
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
        {plan && (
          <div className="pointer-events-none absolute inset-x-2 bottom-2 md:inset-x-auto md:bottom-4 md:left-4 md:w-[460px]">
            <HeatmapControls
              store={heatmapStore}
              startUtc={corridor.data?.start_utc ?? plan.routes[0]?.depart_utc ?? ""}
              hours={corridor.data?.hours ?? 49}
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
