import { useRef, useState } from "react";

import { EXAMPLES, type ExampleTrip } from "../lib/examples";
import { convertWeightField, defaultDepartureLocal, kgToLb, localInputToIso } from "../lib/format";
import type { Place, PlanInput } from "../types/api";
import { PlaceAutocomplete } from "./PlaceAutocomplete";

interface Props {
  pending: boolean;
  onSubmit: (input: PlanInput) => void;
}

type Unit = "lb" | "kg";
const INTERVALS = [10, 25, 50] as const;
const MAX_LB = 120_000;

export function PlanForm({ pending, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [depart, setDepart] = useState(defaultDepartureLocal);
  const [unit, setUnit] = useState<Unit>("lb");
  const [weight, setWeight] = useState("36000");
  const lastConversion = useRef<{ shown: string; value: number } | null>(null);
  const [interval, setInterval] = useState<(typeof INTERVALS)[number]>(25);
  const [error, setError] = useState<string | null>(null);

  const weightLb = (() => {
    const n = Number(weight);
    if (!weight.trim() || !Number.isFinite(n)) return NaN;
    return unit === "lb" ? n : kgToLb(n);
  })();

  const validate = (): string | null => {
    if (!origin) return "Choose an origin from the suggestions.";
    if (!destination) return "Choose a destination from the suggestions.";
    if (!(weightLb > 0)) return "Enter a load weight greater than 0.";
    if (weightLb > MAX_LB) return `Load weight must be at most ${MAX_LB.toLocaleString()} lb.`;
    const t = new Date(depart).getTime();
    if (Number.isNaN(t)) return "Choose a departure date and time.";
    if (t < Date.now() - 5 * 60_000) return "Departure time is in the past.";
    return null;
  };

  const submit = () => {
    const msg = validate();
    if (msg || !origin || !destination) {
      setError(msg);
      return;
    }
    setError(null);
    onSubmit({
      origin,
      destination,
      depart_at: localInputToIso(depart),
      load_weight_lb: Math.round(weightLb),
      interval_miles: interval,
    });
  };

  const runExample = (ex: ExampleTrip) => {
    const dep = defaultDepartureLocal();
    setOrigin(ex.origin);
    setDestination(ex.destination);
    setUnit("lb");
    setWeight(String(ex.loadLb));
    setDepart(dep);
    setError(null);
    onSubmit({
      origin: ex.origin,
      destination: ex.destination,
      depart_at: localInputToIso(dep),
      load_weight_lb: ex.loadLb,
      interval_miles: interval,
    });
  };

  const switchUnit = (next: Unit) => {
    if (next === unit) return;
    const converted = convertWeightField(weight, next, lastConversion.current);
    if (converted) setWeight(converted.shown);
    lastConversion.current = converted;
    setUnit(next);
  };

  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <PlaceAutocomplete
        label="Origin"
        placeholder="City or address, e.g. Denver"
        value={origin}
        onChange={setOrigin}
      />
      <div className="relative">
        <PlaceAutocomplete
          label="Destination"
          placeholder="City or address, e.g. Salt Lake City"
          value={destination}
          onChange={setDestination}
        />
        <button
          type="button"
          onClick={() => {
            setOrigin(destination);
            setDestination(origin);
          }}
          disabled={!origin && !destination}
          aria-label="Swap origin and destination"
          className="absolute right-0 top-0 inline-flex items-center gap-1 text-xs font-semibold text-sky-700 hover:text-sky-900 disabled:text-slate-400"
        >
          <svg
            viewBox="0 0 16 16"
            className="h-3.5 w-3.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            aria-hidden
          >
            <path
              d="M5 2v12M5 2 2.5 4.5M5 2l2.5 2.5M11 14V2m0 12-2.5-2.5M11 14l2.5-2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          Swap
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label
            htmlFor="depart"
            className="mb-1 block text-xs font-semibold tracking-wide text-slate-600"
          >
            Departure (your time)
          </label>
          <input
            id="depart"
            type="datetime-local"
            value={depart}
            onChange={(e) => setDepart(e.target.value)}
            className="w-full rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm text-slate-900 shadow-sm outline-none focus:border-sky-600 focus:ring-2 focus:ring-sky-600/20"
          />
        </div>
        <div>
          <label
            htmlFor="weight"
            className="mb-1 block text-xs font-semibold tracking-wide text-slate-600"
          >
            Load weight
          </label>
          <div className="flex rounded-lg border border-slate-300 bg-white shadow-sm focus-within:border-sky-600 focus-within:ring-2 focus-within:ring-sky-600/20">
            <input
              id="weight"
              type="number"
              inputMode="numeric"
              min={1}
              step={100}
              value={weight}
              onChange={(e) => setWeight(e.target.value)}
              className="w-full min-w-0 rounded-l-lg px-2 py-2 text-sm text-slate-900 outline-none"
            />
            <div className="flex shrink-0 p-0.5" role="group" aria-label="Weight unit">
              {(["lb", "kg"] as const).map((u) => (
                <button
                  key={u}
                  type="button"
                  aria-pressed={unit === u}
                  onClick={() => switchUnit(u)}
                  className={`rounded-md px-2 text-xs font-semibold ${unit === u ? "bg-slate-900 text-white" : "text-slate-600 hover:text-slate-900"}`}
                >
                  {u}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div>
        <span className="mb-1 block text-xs font-semibold tracking-wide text-slate-600">
          Weather checkpoint every
        </span>
        <div className="grid grid-cols-3 rounded-lg bg-slate-100 p-1" role="group">
          {INTERVALS.map((n) => (
            <button
              key={n}
              type="button"
              aria-pressed={interval === n}
              onClick={() => setInterval(n)}
              className={`rounded-md py-1.5 text-sm font-medium transition-colors ${interval === n ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}
            >
              {n} mi
            </button>
          ))}
        </div>
      </div>

      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}

      <button
        type="submit"
        disabled={pending}
        className="w-full rounded-lg bg-slate-900 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-slate-800 disabled:cursor-wait disabled:bg-slate-500"
      >
        {pending ? "Planning…" : "Plan routes"}
      </button>

      <div>
        <p className="mb-1.5 text-xs font-semibold tracking-wide text-slate-600">
          Or try a real trip with live weather
        </p>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3 md:grid-cols-1">
          {EXAMPLES.map((ex) => (
            <button
              key={ex.name}
              type="button"
              disabled={pending}
              onClick={() => runExample(ex)}
              className="group flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-left transition-colors hover:border-slate-900 disabled:opacity-50"
            >
              <span>
                <span className="block text-xs font-semibold text-slate-900">{ex.name}</span>
                <span className="block text-[11px] text-slate-600">
                  {ex.hint} · {ex.loadLb.toLocaleString()} lb
                </span>
              </span>
              <span
                aria-hidden
                className="text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-slate-900"
              >
                →
              </span>
            </button>
          ))}
        </div>
      </div>
    </form>
  );
}
