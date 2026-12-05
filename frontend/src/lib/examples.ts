import type { Place } from "../types/api";

export interface ExampleTrip {
  name: string;
  hint: string;
  origin: Place;
  destination: Place;
  loadLb: number;
}

// Chosen (Dec 2026) by scanning the live forecast along candidate corridors:
// lake-effect snow off Lake Erie, a mountain/winter interstate, and a plains run.
export const EXAMPLES: ExampleTrip[] = [
  {
    name: "Buffalo → Cleveland",
    hint: "Lake-effect snow corridor",
    origin: { label: "Buffalo, NY, US", lat: 42.8864, lon: -78.8784 },
    destination: { label: "Cleveland, OH, US", lat: 41.4993, lon: -81.6944 },
    loadLb: 42_000,
  },
  {
    name: "Denver → Salt Lake City",
    hint: "Rockies, I-80 vs I-70",
    origin: { label: "Denver, CO, US", lat: 39.7392, lon: -104.9903 },
    destination: { label: "Salt Lake City, UT, US", lat: 40.7608, lon: -111.891 },
    loadLb: 36_000,
  },
  {
    name: "Chicago → Minneapolis",
    hint: "Plains, crosswinds",
    origin: { label: "Chicago, IL, US", lat: 41.8781, lon: -87.6298 },
    destination: { label: "Minneapolis, MN, US", lat: 44.9778, lon: -93.265 },
    loadLb: 25_000,
  },
];
