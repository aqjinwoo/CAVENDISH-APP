/* Pure logic ported unchanged from CAVENDISH_APP_FINAL/index.html (same
   thresholds, same order of operations). No DOM here. */
import type { Config, Prediction, Reading, Stage } from "./api";

export const SEND_MS = 250;       // how often a frame goes to the model
export const SEND_W = 640;        // frames are downscaled before sending: the model sees 128 px anyway
export const DEFAULT_SMOOTH = 6;  // rolling average, same as the Gradio version

/* A measurement reproduces the study's unit of analysis: each specimen-day was
   labelled from SIX views combined, not from one photo (Table 4-2: specimen-day
   scores are higher than single-photo scores). The live preview is one image, so
   it is the weaker measurement. Measure collects views while the fruit is turned
   and returns one answer from all of them. */
export const MEASURE_MS = 5000;   // how long to collect
export const MEASURE_MIN = 6;     // refuse to answer on fewer views than the study used
export const MAX_PHOTOS = 3;
export const LOW_CONFIDENCE = 0.55;
export const GOOD_AGREEMENT = 0.7;

/* Photo hints. Guidance only: they never change a prediction. Set from the 11
   saved camera frames and two study photos (2026-11-15): the banana covered
   9.8-23.1% of the frame and its mean brightness was 80-190 (0-255). */
const HINT_COVER = 0.06;
const HINT_DARK = 45;
const HINT_LIGHT = 225;
/* Mean 8x8 thumbnail change below this: "did not turn". NOT yet calibrated on
   real Measures. */
const SAME_SIDE = 6;

export interface Result {
  stage: Stage;
  probs: Record<string, number>;
  conf: number;
  days: number | null;
  band_lo: number | null;
  band_hi: number | null;
  days_from: string | null;
  coverage?: number | null;
  luma?: number | null;
}

/** Average stage probabilities and days over several answers. */
export function average(cfg: Config, list: Prediction[], latest: Prediction): Result {
  const n = list.length;
  const probs: Record<string, number> = {};
  cfg.stages.forEach(c => { probs[c] = list.reduce((s, b) => s + (b.probs[c] || 0), 0) / n; });
  let stage = cfg.stages[0];
  cfg.stages.forEach(c => { if (probs[c] > probs[stage]) stage = c; });
  const ds = list.map(b => b.days).filter((v): v is number => v !== null && v !== undefined);
  return {
    stage, probs, conf: probs[stage],
    days: ds.length ? ds.reduce((a, b) => a + b, 0) / ds.length : null,
    band_lo: latest.band_lo, band_hi: latest.band_hi, days_from: latest.days_from,
    // photo-quality facts of the newest frame, for the hints only
    coverage: latest.coverage, luma: latest.luma,
  };
}

/* The classifier and the shelf-life network are SEPARATE networks. When they
   disagree it is worth saying so. Measured on the real labels: an Unripe
   specimen-day had a median of 14 days left, and only 1.6% had 5 or fewer. */
export interface Clash { stage: Stage; days: number; fits: string | null; p10: number; p90: number }

export function consistency(cfg: Config | null, stage: Stage, days: number | null): Clash | null {
  const T = (cfg && cfg.stage_days) || {};
  const here = T[stage];
  if (!here || days === null || days === undefined) return null;
  if (stage === "Overripe" && days < 1) return null;          // "Under 1 day" fits Overripe
  if (days >= here.p10 && days <= here.p90) return null;     // agrees; say nothing
  let best: string | null = null, bestGap = Infinity;
  Object.keys(T).forEach(st => {
    const gap = Math.abs(days - T[st].median);
    if (gap < bestGap) { bestGap = gap; best = st; }
  });
  return { stage, days: Math.round(days), fits: best && best !== stage ? best : null, p10: here.p10, p90: here.p90 };
}

export function photoHints(r: Result): string[] {
  const h: string[] = [];
  if (r.coverage != null && r.coverage < HINT_COVER)
    h.push("The banana is small in the frame. Move it closer to the camera.");
  if (r.luma != null && r.luma < HINT_DARK)
    h.push("The banana looks very dark. Add light, or move away from a window behind it.");
  if (r.luma != null && r.luma > HINT_LIGHT)
    h.push("The banana looks very bright. Avoid direct sun or a lamp shining on it.");
  return h;
}

/** Did the banana turn during Measure? Compares each view's 8x8 grey thumbnail with the first. */
export function barelyTurned(views: Prediction[]): boolean {
  const s0 = views[0] && views[0].sig;
  if (!s0) return false;
  let most = 0;
  views.forEach(v => {
    if (!v.sig || v.sig.length !== s0.length) return;
    let d = 0;
    for (let i = 0; i < s0.length; i++) d += Math.abs(v.sig[i] - s0[i]);
    most = Math.max(most, d / s0.length);
  });
  return most < SAME_SIDE;
}

/* Which view becomes the saved picture: the one whose OWN prediction is closest
   to the final averaged result, so the thumbnail never contradicts its row.
     1. only views that chose the final stage (fall back to all if none did)
     2. the smallest total difference in the four stage probabilities
     3. shelf life breaks near-ties (30 days apart = one probability point) */
export function pickFrame(cfg: Config, views: Prediction[], result: Result): Prediction | null {
  const withFrame = views.filter(v => v.frame);
  const same = withFrame.filter(v => v.stage === result.stage);
  const pool = same.length ? same : withFrame;
  let best: Prediction | null = null, bestD = Infinity;
  pool.forEach(v => {
    let d = cfg.stages.reduce((s, c) => s + Math.abs((v.probs[c] || 0) - (result.probs[c] || 0)), 0);
    if (result.days != null && v.days != null) d += Math.abs(v.days - result.days) / 30;
    if (d < bestD) { bestD = d; best = v; }
  });
  return best;
}

/** The shelf-life range the panel shows; a bare figure would imply a precision the model lacks. */
export function range(r: { days: number | null; band_lo: number | null; band_hi: number | null }) {
  if (r.days == null || r.band_lo == null || r.band_hi == null) return null;
  return { lo: Math.max(0, r.days - r.band_lo), hi: r.days + r.band_hi };
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

export function fmtTime(s: string): string {
  const d = new Date(String(s).replace(" ", "T"));
  if (isNaN(d.getTime())) return String(s);
  const t = d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const today = new Date().toDateString() === d.toDateString();
  return today ? t : `${d.toLocaleDateString([], { month: "short", day: "numeric" })}, ${t}`;
}

export function fmtShelf(r: Reading): { head: string; range: string | null } {
  if (r.stage === "Spoilage") return { head: "Spoiled", range: null };
  if (r.days == null) return { head: "—", range: null };
  const n = Math.round(r.days);
  const head = r.days < 1 ? "Under 1 day" : plural(n, "day");
  const rng = r.range_low != null && r.range_high != null
    ? `${Math.round(r.range_low)}–${Math.round(r.range_high)}` : null;
  return { head, range: rng };
}

/* Sorting of the saved list. Display only: the CSV export keeps its own order.
   Stage sorts in ripening order; empty values always go last. */
export type SortKey = "id" | "stage" | "confidence" | "days" | "agreement_pct" | "time";
export interface Sort { key: SortKey; dir: "asc" | "desc" }
export const SORT_KEYS: SortKey[] = ["id", "stage", "confidence", "days", "agreement_pct", "time"];
const STAGE_ORDER: Record<string, number> = { Unripe: 0, Ripe: 1, Overripe: 2, Spoilage: 3 };

function sortValue(r: Reading, key: SortKey): number | string | null {
  if (key === "stage") return r.stage in STAGE_ORDER ? STAGE_ORDER[r.stage] : null;
  if (key === "days") return r.stage === "Spoilage" ? 0 : (r.days == null ? null : +r.days);
  if (key === "time") return r.time ? String(r.time) : null;   // "YYYY-MM-DD HH:MM:SS" sorts as text
  const v = (r as any)[key];
  return v == null || v === "" ? null : +v;
}

export function sortReadings(list: Reading[], { key, dir }: Sort): Reading[] {
  const sgn = dir === "asc" ? 1 : -1;
  return list.slice().sort((a, b) => {
    const x = sortValue(a, key), y = sortValue(b, key);
    if (x === null && y === null) return a.id - b.id;
    if (x === null) return 1;
    if (y === null) return -1;
    if (x < y) return -sgn;
    if (x > y) return sgn;
    return a.id - b.id;
  });
}

/** Header click: a new column starts with the order people expect. */
export const firstDir = (key: SortKey): "asc" | "desc" =>
  key === "stage" || key === "days" ? "asc" : "desc";

export const tcol = (s: string) => `var(--t-${String(s).toLowerCase()})`;
