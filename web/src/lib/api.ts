/* The HTTP API of server.py (routes in server.py); the frontend never computes
   a prediction itself. */

export type Stage = "Unripe" | "Ripe" | "Overripe" | "Spoilage";

export interface ModelInfo {
  name: string;
  mae: number | null;
  acc: number | null;
  f1: number | null;
  params: number | null;
  mb: number | null;
  use: string | null;
  shelflife: boolean;
  days_from: string | null;
}

export interface StageDays { p10: number; median: number; p90: number; n: number }

export interface Config {
  models: ModelInfo[];
  default: string;
  stages: Stage[];
  what: Record<string, string>;
  colours: Record<string, string>;
  temp: string;
  smooth: number;
  stage_days: Record<string, StageDays>;
}

/** Normalized [0..1] YOLO bounding box in source-frame coordinates. */
export interface BoundingBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  det_conf?: number;
}

/** One answer from /api/predict for a frame that contained a banana. */
export interface Prediction {
  stage: Stage;
  conf: number;
  probs: Record<string, number>;
  days: number | null;
  band_lo: number | null;
  band_hi: number | null;
  days_from: string | null;
  coverage?: number | null;
  luma?: number | null;
  sig?: number[];
  boxes?: BoundingBox[];
  ms?: number;
  /** the data URL this answer was computed from (client side only) */
  frame?: string;
}

export type PredictResponse =
  | ({ ok: true; detected: true } & Prediction)
  | { ok: true; detected: false; reason?: string; boxes?: BoundingBox[]; ms?: number }
  | { ok: false; error?: string };

export interface Reading {
  id: number;
  time: string;
  model: string;
  stage: Stage;
  confidence: number | null;
  days: number | null;
  range_low: number | null;
  range_high: number | null;
  views: number | null;
  agreed: number | null;
  agreement_pct: number | null;
  image: string | null;
  days_from: string | null;
}

export interface NewReading {
  model: string;
  stage: Stage;
  confidence: number;
  days: number | null;
  range_low: number | null;
  range_high: number | null;
  views: number;
  agreed: number;
  image: string | null;
}

const json = { "Content-Type": "application/json" };

export async function getConfig(): Promise<Config> {
  const res = await fetch("/api/models");
  return res.json();
}

export async function predict(image: string, model: string, live: boolean): Promise<PredictResponse> {
  const res = await fetch("/api/predict", {
    method: "POST", headers: json, body: JSON.stringify({ image, model, live }),
  });
  return res.json();
}

export async function listReadings(): Promise<Reading[] | null> {
  const j = await (await fetch("/api/readings")).json();
  return j && j.ok ? j.readings : null;
}

export type SaveResult = { ok: true; id: number } | { ok: false; message: string };

export async function saveReading(body: NewReading): Promise<SaveResult> {
  try {
    const res = await fetch("/api/readings", { method: "POST", headers: json, body: JSON.stringify(body) });
    let j: any = null;
    try { j = await res.json(); } catch { /* reported below */ }
    if (res.status === 404 || res.status === 405)
      return { ok: false, message: "Not saved: the launcher running now is an older version. Close it, start it again, then reload this page." };
    if (j && j.ok) return { ok: true, id: j.reading.id };
    return { ok: false, message: `Not saved: ${(j && j.error) || "HTTP " + res.status}` };
  } catch {
    return { ok: false, message: "Not saved: the app did not answer. Check the launcher window." };
  }
}

/** Returns an error message, or null when it worked. */
export async function deleteReading(id: number): Promise<string | null> {
  try {
    const res = await fetch(`/api/readings/${id}`, { method: "DELETE" });
    const j = await res.json().catch(() => null);
    if (!res.ok && res.status !== 404) return (j && j.error) || `HTTP ${res.status}`;
    return null;
  } catch {
    return "The app did not answer. Check the launcher window.";
  }
}

export async function clearReadings(): Promise<string | null> {
  try {
    const res = await fetch("/api/readings", { method: "DELETE" });
    const j = await res.json().catch(() => null);
    if (!res.ok) return (j && j.error) || `HTTP ${res.status}`;
    return null;
  } catch {
    return "The app did not answer. Check the launcher window.";
  }
}
