import { formatDuration, formatLocalDateTime, formatLocalTime, formatMiles } from "../lib/format";
import { RISK_COLOR, RISK_LABEL, RISK_ORDER } from "../lib/risk";
import type { PlanResponse, RiskKey, RoutePlan } from "../types/api";

/** The worst level a route passes through (any miles at that level). */
function worstLevel(route: RoutePlan): RiskKey {
  return [...RISK_ORDER].reverse().find((k) => route.risk_miles[k] > 0.05) ?? "low";
}

function WorstChip({ level }: { level: RiskKey }) {
  const dark = level === "moderate" || level === "high";
  return (
    <span
      className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
      style={{ background: RISK_COLOR[level], color: dark ? "#1f2937" : "#fff" }}
    >
      {level === "low" ? "All clear" : `Worst: ${RISK_LABEL[level]}`}
    </span>
  );
}

function RiskBar({ route }: { route: RoutePlan }) {
  const total = route.distance_miles || 1;
  return (
    <div>
      <div
        className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-100"
        role="img"
        aria-label={RISK_ORDER.filter((k) => route.risk_miles[k] > 0)
          .map((k) => `${RISK_LABEL[k]} ${Math.round(route.risk_miles[k])} miles`)
          .join(", ")}
      >
        {RISK_ORDER.map((k) =>
          route.risk_miles[k] > 0 ? (
            <div
              key={k}
              style={{
                width: `${(route.risk_miles[k] / total) * 100}%`,
                background: RISK_COLOR[k],
              }}
              title={`${RISK_LABEL[k]}: ${Math.round(route.risk_miles[k])} mi`}
            />
          ) : null,
        )}
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-slate-600">
        {RISK_ORDER.filter((k) => route.risk_miles[k] > 0).map((k) => (
          <span key={k} className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-sm" style={{ background: RISK_COLOR[k] }} />
            {RISK_LABEL[k]} {Math.round(route.risk_miles[k])} mi
          </span>
        ))}
      </div>
    </div>
  );
}

interface CardProps {
  route: RoutePlan;
  recommended: boolean;
  selected: boolean;
  onSelect: () => void;
  onHover: (hovering: boolean) => void;
}

function RouteCard({ route, recommended, selected, onSelect, onHover }: CardProps) {
  const severe = route.risk_miles.severe;
  const high = route.risk_miles.high;
  const nt = route.risk_miles.no_travel;
  return (
    <button
      type="button"
      onClick={onSelect}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      onFocus={() => onHover(true)}
      onBlur={() => onHover(false)}
      aria-pressed={selected}
      className={`w-full rounded-xl border bg-white p-3 text-left shadow-sm transition-all hover:shadow-md ${
        selected ? "border-slate-900 ring-1 ring-slate-900" : "border-slate-200"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="flex h-7 w-7 items-center justify-center rounded-md bg-slate-900 text-sm font-bold text-white">
            {route.label}
          </span>
          <div>
            <div className="text-sm font-semibold text-slate-900">
              {formatDuration(route.duration_s)} · {formatMiles(route.distance_miles)}
            </div>
            <div className="text-xs text-slate-500">
              Arrive {formatLocalDateTime(route.arrive_utc)}
            </div>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          {recommended && (
            <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-600/30">
              Recommended
            </span>
          )}
          <WorstChip level={worstLevel(route)} />
        </div>
      </div>

      <div className="mt-3">
        <RiskBar route={route} />
      </div>

      <dl className="mt-2.5 grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg bg-slate-50 py-1.5">
          <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-500">
            {nt > 0 ? "No-Travel" : "Severe"}
          </dt>
          <dd
            className={`text-sm font-semibold ${nt > 0 || severe > 0 ? "text-red-700" : "text-slate-900"}`}
          >
            {Math.round(nt > 0 ? nt : severe)} mi
          </dd>
        </div>
        <div className="rounded-lg bg-slate-50 py-1.5">
          <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-500">High</dt>
          <dd
            className={`text-sm font-semibold ${high > 0 ? "text-orange-700" : "text-slate-900"}`}
          >
            {Math.round(high)} mi
          </dd>
        </div>
        <div className="rounded-lg bg-slate-50 py-1.5">
          <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-500">
            Avg risk
          </dt>
          <dd className="text-sm font-semibold text-slate-900">
            {route.average_risk.toFixed(2)}
            <span className="text-[10px] font-normal text-slate-500"> /4</span>
          </dd>
        </div>
      </dl>
      {route.via_generated && (
        <p className="mt-2 text-[11px] text-slate-500">
          Alternative generated through a via-point (provider returned fewer than 3 routes).
        </p>
      )}
    </button>
  );
}

interface Props {
  plan: PlanResponse;
  selectedId: string;
  onSelect: (id: string) => void;
  onHover: (id: string | null) => void;
}

export function RouteResults({ plan, selectedId, onSelect, onHover }: Props) {
  return (
    <section aria-label="Route options" className="space-y-3">
      {plan.not_recommended && (
        <div role="alert" className="rounded-xl border border-red-300 bg-red-50 p-3 text-sm">
          <p className="font-semibold text-red-900">Not recommended to depart at this time</p>
          <p className="mt-1 text-red-800">
            Every route crosses No-Travel conditions. The least-bad route is shown below. No-Travel
            checkpoints on it:
          </p>
          <ul className="mt-1.5 space-y-0.5 text-red-900">
            {plan.no_travel_checkpoints.slice(0, 5).map((c) => (
              <li key={c.mile}>
                Mile {Math.round(c.mile)} at {formatLocalTime(c.eta_utc)}: {c.reasons.join("; ")}
              </li>
            ))}
          </ul>
        </div>
      )}
      {plan.warnings.map((w) => (
        <div
          key={w}
          role="status"
          className="rounded-xl border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900"
        >
          {w}
        </div>
      ))}
      <RecommendedHero plan={plan} onSelect={onSelect} />
      <h2 className="pt-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
        All {plan.routes.length} routes
      </h2>
      {plan.routes.map((r) => (
        <RouteCard
          key={r.id}
          route={r}
          recommended={r.id === plan.recommended_route_id}
          selected={r.id === selectedId}
          onSelect={() => onSelect(r.id)}
          onHover={(h) => onHover(h ? r.id : null)}
        />
      ))}
      <p className="text-[11px] leading-relaxed text-slate-500">
        Ranked by No-Travel miles, then Severe miles, High miles, average risk and drive time. Each
        stretch between checkpoints takes the worse of its two ends. Routing via{" "}
        {plan.routing_provider}; weather from Open-Meteo.
      </p>
    </section>
  );
}

function RecommendedHero({
  plan,
  onSelect,
}: {
  plan: PlanResponse;
  onSelect: (id: string) => void;
}) {
  const r = plan.routes.find((x) => x.id === plan.recommended_route_id);
  if (!r) return null;
  const tone = plan.not_recommended ? "bg-red-900" : "bg-slate-900";
  return (
    <div className={`rounded-xl ${tone} p-3.5 text-white shadow-sm`}>
      <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wide text-white/70">
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="currentColor" aria-hidden>
          <path d="M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1Zm3.2 5.3-3.7 4a.75.75 0 0 1-1.1 0L4.8 8.6a.75.75 0 1 1 1.1-1l1 1 3.2-3.4a.75.75 0 0 1 1.1 1Z" />
        </svg>
        {plan.not_recommended ? "Least risky (not recommended now)" : "Recommended route"}
      </div>
      <div className="mt-1.5 flex items-baseline justify-between gap-2">
        <p className="text-lg font-bold">
          Route {r.label}{" "}
          <span className="text-sm font-medium text-white/80">
            {formatDuration(r.duration_s)} · {formatMiles(r.distance_miles)}
          </span>
        </p>
        <button
          type="button"
          onClick={() => onSelect(r.id)}
          className="shrink-0 rounded-md bg-white/10 px-2 py-1 text-xs font-semibold hover:bg-white/20"
        >
          Show on map
        </button>
      </div>
      <p className="mt-1 text-sm leading-relaxed text-white/90">
        {plan.recommendation_explanation}
      </p>
      <p className="mt-1.5 text-xs text-white/70">Arrive {formatLocalDateTime(r.arrive_utc)}</p>
    </div>
  );
}
