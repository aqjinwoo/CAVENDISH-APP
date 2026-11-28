<script lang="ts">
  /* Photo viewer with zoom, ported from FINAL: a click zooms in where you point
     (click again to fit), the wheel zooms in steps, a zoomed photo can be
     dragged, and the buttons and the + - 0 keys do the same. The photo never
     leaves the frame. */
  import { Maximize, Minus, Plus, X } from "@lucide/svelte";
  import { app } from "../lib/app.svelte";
  import { fmtShelf, fmtTime } from "../lib/logic";
  import type { Reading } from "../lib/api";

  let { reading = $bindable() }: { reading: Reading | null } = $props();

  let dialog: HTMLDialogElement;
  let view = $state() as HTMLDivElement;
  const MAX = 5;
  let s = $state(1), x = $state(0), y = $state(0);
  let dragging = $state(false);

  $effect(() => {
    if (reading && dialog && !dialog.open) { reset(); dialog.showModal(); }
  });

  function clamp() {
    if (!view) return;
    const w = view.clientWidth, h = view.clientHeight;
    x = Math.min(0, Math.max(w * (1 - s), x));
    y = Math.min(0, Math.max(h * (1 - s), y));
  }
  function reset() { s = 1; x = 0; y = 0; }
  function zoomTo(s2: number, px?: number, py?: number) {
    if (px == null || py == null) { px = view.clientWidth / 2; py = view.clientHeight / 2; }
    s2 = Math.min(MAX, Math.max(1, s2));
    x = px - (px - x) * (s2 / s);
    y = py - (py - y) * (s2 / s);
    s = s2; clamp();
  }
  const at = (e: MouseEvent) => { const b = view.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top] as const; };

  let drag: { x: number; y: number; ox: number; oy: number; moved: boolean } | null = null;
  function down(e: PointerEvent) {
    if ((e.target as Element).closest(".zoom")) return;
    drag = { x: e.clientX, y: e.clientY, ox: x, oy: y, moved: false };
    view.setPointerCapture(e.pointerId);
  }
  function move(e: PointerEvent) {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
    if (drag.moved && s > 1) { dragging = true; x = drag.ox + dx; y = drag.oy + dy; clamp(); }
  }
  function up(e: PointerEvent) {
    if (!drag) return;
    dragging = false;
    if (!drag.moved) { const [px, py] = at(e); if (s > 1.001) reset(); else zoomTo(2.5, px, py); }
    drag = null;
  }
  function wheel(e: WheelEvent) {
    e.preventDefault();
    const [px, py] = at(e);
    zoomTo(s * (e.deltaY < 0 ? 1.25 : 0.8), px, py);
  }
  function key(e: KeyboardEvent) {
    if (e.key === "+" || e.key === "=") { e.preventDefault(); zoomTo(s * 1.5); }
    else if (e.key === "-") { e.preventDefault(); zoomTo(s / 1.5); }
    else if (e.key === "0") { e.preventDefault(); reset(); }
  }
  function nonPassiveWheel(node: HTMLElement) {
    node.addEventListener("wheel", wheel, { passive: false });
    return { destroy: () => node.removeEventListener("wheel", wheel) };
  }
</script>

<svelte:window onresize={() => { if (dialog?.open) clamp(); }} />

<dialog bind:this={dialog} aria-label="Reading image" onkeydown={key}
        onclose={() => { reset(); reading = null; }}
        onclick={e => { if (e.target === dialog) dialog.close(); }}>
  {#if reading}
    {@const sh = fmtShelf(reading)}
    <div class="box">
      <!-- svelte-ignore a11y_no_static_element_interactions (the keys + - 0 work on the whole dialog) -->
      <div class="view" class:zoomed={s > 1.001} class:dragging bind:this={view}
           onpointerdown={down} onpointermove={move} onpointerup={up}
           onpointercancel={() => { drag = null; dragging = false; }} use:nonPassiveWheel>
        <img src="/readings/{reading.id}.jpg" alt="Reading {app.numberOf(reading.id)}, {reading.stage}" draggable="false"
             style="transform:translate({x}px,{y}px) scale({s})" />
        <div class="zoom">
          <button type="button" aria-label="Zoom out" onclick={() => zoomTo(s / 1.5)}><Minus size={15} /></button>
          <span class="num" aria-live="polite">{Math.round(s * 100)}%</span>
          <button type="button" aria-label="Zoom in" onclick={() => zoomTo(s * 1.5)}><Plus size={15} /></button>
          <button type="button" aria-label="Fit the whole photo" title="Fit" onclick={reset}><Maximize size={14} /></button>
        </div>
      </div>
      <div class="cap">
        <i style="background:{(app.cfg && app.cfg.colours[reading.stage]) || '#888'}"></i>
        <b>#{app.numberOf(reading.id)} · {reading.stage}</b>
        <span>{`· ${sh.head}${sh.range ? ` (${sh.range})` : ""} · ${reading.model} · ${fmtTime(reading.time)}`}</span>
        <span class="hint">Click or scroll to zoom, drag to move</span>
      </div>
      <button class="btn quiet sm close" type="button" aria-label="Close" onclick={() => dialog.close()}><X size={16} /></button>
    </div>
  {/if}
</dialog>

<style>
  dialog {
    width: min(960px, calc(100vw - 32px)); max-height: calc(100vh - 32px);
    padding: 0; border: 1px solid var(--line); border-radius: var(--r-md);
    background: var(--surface); color: var(--ink);
  }
  dialog::backdrop { background: rgba(0, 0, 0, .6); }
  .box { position: relative; }
  .view {
    position: relative; overflow: hidden; height: min(70vh, 640px);
    background: var(--video); cursor: zoom-in; touch-action: none; user-select: none;
  }
  .view.zoomed { cursor: grab; }
  .view.dragging { cursor: grabbing; }
  img {
    width: 100%; height: 100%; object-fit: contain; display: block;
    transform-origin: 0 0;
  }
  .zoom {
    position: absolute; right: var(--s-3); bottom: var(--s-3);
    display: flex; align-items: center; gap: 2px;
    background: var(--surface); border: 1px solid var(--line); border-radius: var(--r-sm);
    padding: 2px; cursor: default;
  }
  .zoom button {
    all: unset; display: flex; align-items: center; justify-content: center;
    width: 28px; height: 28px; border-radius: 3px; cursor: pointer; color: var(--ink-2);
  }
  .zoom button:hover { background: var(--hover); }
  .zoom button:focus-visible { outline: 2px solid var(--accent); }
  .zoom span { min-width: 4.5ch; text-align: center; font-size: 12.5px; color: var(--ink-2); }
  .cap { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: var(--s-3) var(--s-4); font-size: 14px; }
  .cap i { width: 10px; height: 10px; border-radius: 2px; }
  .cap b { font-weight: 600; }
  .hint { margin-left: auto; color: var(--muted); font-size: 12.5px; }
  .close {
    position: absolute; top: var(--s-2); right: var(--s-2); width: 32px; padding: 0;
    background: var(--surface); border: 1px solid var(--line);
  }
  @media (max-width: 620px) { .hint { display: none; } }
</style>
