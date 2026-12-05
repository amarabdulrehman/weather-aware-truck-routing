import { formatDuration, formatLocalDateTime, formatLocalTime, formatMiles } from "../lib/format";
import { RISK_COLOR, RISK_LABEL, RISK_ORDER } from "../lib/risk";
import type { PlanResponse, RoutePlan } from "../types/api";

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
        {recommended && (
          <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-800 ring-1 ring-emerald-600/30">
            Recommended
          </span>
        )}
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
      <p className="rounded-xl bg-slate-900 p-3 text-sm leading-relaxed text-white">
        {plan.recommendation_explanation}
      </p>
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
