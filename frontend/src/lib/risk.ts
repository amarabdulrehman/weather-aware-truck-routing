import type { RiskKey } from "../types/api";

export const RISK_ORDER: RiskKey[] = ["low", "moderate", "high", "severe", "no_travel"];

export const RISK_LABEL: Record<RiskKey, string> = {
  low: "Low",
  moderate: "Moderate",
  high: "High",
  severe: "Severe",
  no_travel: "No Travel",
};

// Ordered by lightness as well as hue so the scale still reads for colour-blind
// users; every use is also paired with a text label.
export const RISK_COLOR: Record<RiskKey, string> = {
  low: "#1a9e77",
  moderate: "#f2c12e",
  high: "#ee7a1a",
  severe: "#c9252c",
  no_travel: "#3f1159",
};

export const RISK_TEXT_ON: Record<RiskKey, string> = {
  low: "#ffffff",
  moderate: "#1f2937",
  high: "#1f2937",
  severe: "#ffffff",
  no_travel: "#ffffff",
};

export function riskKeyFromScore(score: number): RiskKey {
  return RISK_ORDER[Math.max(0, Math.min(4, Math.round(score)))] as RiskKey;
}

/** MapLibre `match` expression colouring a feature by its `level` property. */
export function levelColorExpression(prop = "level"): unknown[] {
  return ["match", ["get", prop], ...RISK_ORDER.flatMap((k) => [k, RISK_COLOR[k]]), "#888888"];
}
