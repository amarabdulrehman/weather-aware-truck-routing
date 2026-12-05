import type { CorridorResponse, Place, PlanInput, PlanResponse } from "../types/api";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
  }
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    // non-JSON error page (e.g. proxy timeout)
  }
  if (!res.ok) {
    const msg =
      body && typeof body === "object" && "error" in body
        ? String((body as { error: unknown }).error)
        : `Request failed (HTTP ${res.status}).`;
    throw new ApiError(msg, res.status);
  }
  return body as T;
}

export const api = {
  health: (signal?: AbortSignal) => request<{ status: string }>("/api/health", { signal }),
  geocode: (q: string, signal?: AbortSignal) =>
    request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(q)}`, { signal }).then(
      (r) => r.results,
    ),
  plan: (input: PlanInput) =>
    request<PlanResponse>("/api/plan", { method: "POST", body: JSON.stringify(input) }),
  corridor: (planId: string, signal?: AbortSignal) =>
    request<CorridorResponse>("/api/corridor-forecast", {
      method: "POST",
      body: JSON.stringify({ plan_id: planId }),
      signal,
    }),
};
