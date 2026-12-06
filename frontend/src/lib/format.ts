export const LB_PER_KG = 2.20462262;

export function kgToLb(kg: number): number {
  return kg * LB_PER_KG;
}

export function lbToKg(lb: number): number {
  return lb / LB_PER_KG;
}

/**
 * Convert the weight field to the other unit. `exact` is the unrounded result of the last
 * conversion; if the field still shows it, convert from that, so lb → kg → lb returns the
 * original value (36,000 → 16,329 → 36,000, not 35,999).
 */
export function convertWeightField(
  shown: string,
  to: "lb" | "kg",
  exact: { shown: string; value: number } | null,
): { shown: string; value: number } | null {
  const n = exact && exact.shown === shown ? exact.value : Number(shown);
  if (!shown.trim() || !Number.isFinite(n)) return null;
  const value = to === "kg" ? lbToKg(n) : kgToLb(n);
  return { shown: String(Math.round(value)), value };
}

export function formatDuration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

export function formatMiles(miles: number): string {
  return `${Math.round(miles).toLocaleString("en-US")} mi`;
}

/** e.g. "Tue 14:00" in the viewer's local time zone. */
export function formatLocalTime(iso: string | Date, timeZone?: string): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone,
  }).format(d);
}

/** e.g. "Tue, Dec 8, 14:05" in the viewer's local time zone. */
export function formatLocalDateTime(iso: string | Date, timeZone?: string): string {
  const d = typeof iso === "string" ? new Date(iso) : iso;
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone,
  }).format(d);
}

/** Value for an <input type="datetime-local"> one hour from `now`, in local time. */
export function defaultDepartureLocal(now: Date = new Date()): string {
  const d = new Date(now.getTime() + 60 * 60 * 1000);
  d.setSeconds(0, 0);
  return toLocalInputValue(d);
}

export function toLocalInputValue(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` +
    `T${pad(d.getHours())}:${pad(d.getMinutes())}`
  );
}

/** datetime-local value (viewer's zone) → ISO 8601 UTC string the API accepts. */
export function localInputToIso(value: string): string {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) throw new Error("Invalid date");
  return d.toISOString();
}
