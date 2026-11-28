import type { BoundingBox } from "./api";

export interface Overlay {
  mode: "ok" | "warn";
  boxes: BoundingBox[];
  label?: string;
  colour?: string;
}

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Map a normalized [0..1] box from source media space (mw x mh) into the
 * displayed CSS container space (cw x ch), matching object-fit and optional
 * horizontal selfie mirroring.
 */
export function mapBoxRect(
  box: BoundingBox,
  cw: number,
  ch: number,
  mw: number,
  mh: number,
  fit: "cover" | "contain",
  mirrored: boolean,
): Rect | null {
  if (cw <= 0 || ch <= 0 || mw <= 0 || mh <= 0) return null;
  const scale = fit === "cover" ? Math.max(cw / mw, ch / mh) : Math.min(cw / mw, ch / mh);
  const drawnW = mw * scale;
  const drawnH = mh * scale;
  const offX = (cw - drawnW) / 2;
  const offY = (ch - drawnH) / 2;

  const ux1 = offX + box.x1 * drawnW;
  const ux2 = offX + box.x2 * drawnW;
  const uy1 = offY + box.y1 * drawnH;
  const uy2 = offY + box.y2 * drawnH;

  const x = mirrored ? cw - ux2 : ux1;
  return {
    x,
    y: uy1,
    w: Math.max(0, ux2 - ux1),
    h: Math.max(0, uy2 - uy1),
  };
}

function drawPill(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  bg: string,
  fg = "#FFFFFF",
) {
  ctx.font = "600 12px system-ui, -apple-system, 'Segoe UI', sans-serif";
  const padX = 8;
  const padY = 4;
  const metrics = ctx.measureText(text);
  const pw = Math.ceil(metrics.width + padX * 2);
  const ph = 22;

  ctx.fillStyle = bg;
  ctx.beginPath();
  ctx.roundRect(x, y, pw, ph, 4);
  ctx.fill();

  ctx.fillStyle = fg;
  ctx.textBaseline = "middle";
  ctx.fillText(text, x + padX, y + ph / 2 + 0.5);
}

/** Render bounding boxes and readable labels onto the un-mirrored overlay canvas. */
export function drawOverlay(
  canvas: HTMLCanvasElement,
  overlay: Overlay | null,
  mediaW: number,
  mediaH: number,
  fit: "cover" | "contain",
  mirrored: boolean,
) {
  const cw = canvas.clientWidth;
  const ch = canvas.clientHeight;
  if (!cw || !ch) return;

  const dpr = window.devicePixelRatio || 1;
  const pw = Math.round(cw * dpr);
  const ph = Math.round(ch * dpr);
  if (canvas.width !== pw || canvas.height !== ph) {
    canvas.width = pw;
    canvas.height = ph;
  }

  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, cw, ch);

  if (!overlay || !overlay.boxes.length || !mediaW || !mediaH) return;

  const stroke = overlay.mode === "warn" ? "#E5484D" : (overlay.colour || "#3F9A5C");
  const multi = overlay.mode === "warn" && overlay.boxes.length > 1;

  overlay.boxes.forEach((box, idx) => {
    const r = mapBoxRect(box, cw, ch, mediaW, mediaH, fit, mirrored);
    if (!r || r.w < 2 || r.h < 2) return;

    ctx.save();
    ctx.fillStyle = overlay.mode === "warn" ? "rgba(229, 72, 77, 0.10)" : "rgba(255, 255, 255, 0.06)";
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.roundRect(r.x, r.y, r.w, r.h, 4);
    ctx.fill();
    ctx.stroke();

    const confPct = box.det_conf != null ? `${Math.round(box.det_conf * 100)}%` : "";
    const tag = multi
      ? `Banana ${idx + 1}${confPct ? ` · ${confPct}` : ""}`
      : (overlay.label || (confPct ? `Banana · ${confPct}` : "Banana"));

    ctx.font = "600 12px system-ui, -apple-system, 'Segoe UI', sans-serif";
    const pillW = Math.ceil(ctx.measureText(tag).width + 16);
    const lx = Math.max(4, Math.min(cw - pillW - 4, r.x));
    const ly = r.y >= 28 ? r.y - 26 : Math.min(ch - 26, r.y + 4);
    drawPill(ctx, tag, lx, ly, stroke);
    ctx.restore();
  });

  if (multi && overlay.label) {
    ctx.save();
    ctx.font = "600 12px system-ui, -apple-system, 'Segoe UI', sans-serif";
    const text = overlay.label;
    const pw2 = Math.ceil(ctx.measureText(text).width + 20);
    const bx = Math.max(8, (cw - pw2) / 2);
    const by = ch - 34;
    drawPill(ctx, text, bx, by, "rgba(176, 52, 71, 0.92)");
    ctx.restore();
  }
}
