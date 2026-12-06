import { formatLocalDateTime } from "../lib/format";
import type { PlanInput } from "../types/api";

/** One-line recap of the planned trip, shown instead of the form once results are up. */
export function TripSummary({ input, onEdit }: { input: PlanInput; onEdit: () => void }) {
  const short = (label: string) => label.split(",")[0];
  return (
    <div className="flex items-start justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold text-slate-900">
          {short(input.origin.label)} <span className="text-slate-400">→</span>{" "}
          {short(input.destination.label)}
        </p>
        <p className="mt-0.5 text-xs text-slate-600">
          Leave {formatLocalDateTime(input.depart_at)} · {input.load_weight_lb.toLocaleString()} lb
          · checkpoint every {input.interval_miles} mi
        </p>
      </div>
      <button
        type="button"
        onClick={onEdit}
        className="shrink-0 rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-semibold text-slate-700 hover:border-slate-900 hover:text-slate-900"
      >
        Edit trip
      </button>
    </div>
  );
}
