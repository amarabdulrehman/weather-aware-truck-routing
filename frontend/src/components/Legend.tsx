import { RISK_COLOR, RISK_LABEL, RISK_ORDER } from "../lib/risk";

export function Legend() {
  return (
    <div className="pointer-events-auto rounded-lg border border-slate-200 bg-white/95 px-2.5 py-2 text-[11px] shadow-md backdrop-blur">
      <div className="mb-1 font-semibold text-slate-700">Risk</div>
      <ul className="space-y-0.5">
        {RISK_ORDER.map((k) => (
          <li key={k} className="flex items-center gap-1.5 text-slate-700">
            <span className="h-2.5 w-4 rounded-sm" style={{ background: RISK_COLOR[k] }} />
            {RISK_LABEL[k]}
          </li>
        ))}
      </ul>
    </div>
  );
}
