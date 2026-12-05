import type { HeatmapMode } from "./frames";

/**
 * Tiny external store for the heatmap slider. The map subscribes imperatively
 * (calling source.setData) so dragging the slider never re-renders the map
 * component tree; only the slider label re-renders via useSyncExternalStore.
 */
export interface HeatmapState {
  hour: number;
  mode: HeatmapMode;
  visible: boolean;
}

type Listener = (s: HeatmapState) => void;

export function createHeatmapStore(initial: HeatmapState) {
  let state = initial;
  const listeners = new Set<Listener>();
  return {
    get: () => state,
    set(patch: Partial<HeatmapState>) {
      const next = { ...state, ...patch };
      if (next.hour === state.hour && next.mode === state.mode && next.visible === state.visible) {
        return;
      }
      state = next;
      listeners.forEach((l) => l(state));
    },
    subscribe(l: Listener) {
      listeners.add(l);
      return () => {
        listeners.delete(l);
      };
    },
  };
}

export type HeatmapStore = ReturnType<typeof createHeatmapStore>;

export const heatmapStore = createHeatmapStore({ hour: 0, mode: "risk", visible: true });
