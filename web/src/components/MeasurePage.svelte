<script lang="ts">
  import { onMount } from "svelte";
  import { Pause, Play, Timer, Upload } from "@lucide/svelte";
  import Readout from "./Readout.svelte";
  import { app } from "../lib/app.svelte";
  import { MAX_PHOTOS } from "../lib/logic";
  import { drawOverlay } from "../lib/overlay";

  let video: HTMLVideoElement;
  let canvas: HTMLCanvasElement;
  let overlayCanvas: HTMLCanvasElement;
  let viewEl: HTMLDivElement;
  let file: HTMLInputElement;
  let viewResize = $state(0);

  onMount(() => {
    app.boot(video, canvas);
    const ro = new ResizeObserver(() => { viewResize++; });
    ro.observe(viewEl);
    return () => ro.disconnect();
  });

  $effect(() => {
    const ov = app.overlay;
    const still = app.still;
    const _mt = app.mediaTick;
    const _vr = viewResize;
    if (!overlayCanvas) return;
    const isPhoto = still === "photo";
    const mw = still === "none" ? (video?.videoWidth || 0) : (canvas?.width || 0);
    const mh = still === "none" ? (video?.videoHeight || 0) : (canvas?.height || 0);
    drawOverlay(overlayCanvas, ov, mw, mh, isPhoto ? "contain" : "cover", !isPhoto);
  });

  function onFiles(e: Event & { currentTarget: HTMLInputElement }) {
    const files = e.currentTarget.files;
    if (files) app.upload([...files]);
    e.currentTarget.value = "";
  }
</script>

<main class="grid">
  <section class="camera panel" aria-label="Camera">
    <div class="head">
      <h2>Camera</h2>
      <select class="select" aria-label="Camera" value={app.camId}
              disabled={app.camListState !== "ok"}
              onchange={e => app.changeCamera(e.currentTarget.value)}>
        {#if app.camListState === "detecting"}<option value="">Detecting…</option>
        {:else if app.camListState === "none"}<option value="">No camera found</option>
        {:else}
          {#each app.cams as c, i (i)}<option value={c.id}>{c.label}</option>{/each}
        {/if}
      </select>
    </div>

    <div class="view" bind:this={viewEl}>
      <video bind:this={video} playsinline muted autoplay onloadedmetadata={() => app.bumpMedia()}></video>
      <canvas bind:this={canvas} class:hidden={app.still === "none"} class:photo={app.still === "photo"}></canvas>
      <canvas bind:this={overlayCanvas} class="overlay" aria-hidden="true"></canvas>
      <span class="state">{app.camState}</span>
      {#if app.camNote && app.still === "none"}<p class="note">{app.camNote}</p>{/if}
      {#if app.panel.kind === "measuring"}
        <div class="mbar" aria-hidden="true"><div style="width:{app.panel.pct.toFixed(0)}%"></div></div>
      {/if}
    </div>

    <div class="actions">
      <button class="btn primary" type="button" disabled={app.measuring} onclick={() => app.startMeasure()}>
        <Timer size={16} /> {app.measureText}
      </button>
      <button class="btn" type="button" aria-pressed={app.frozen} onclick={() => app.pressFreeze()}>
        {#if app.frozen || app.held}<Play size={16} />{:else}<Pause size={16} />{/if}
        {app.freezeText}
      </button>
      <button class="btn" type="button" disabled={app.uploading} onclick={() => file.click()}>
        <Upload size={16} /> Upload a photo
      </button>
      <input bind:this={file} type="file" accept="image/*" multiple class="sr" tabindex="-1" onchange={onFiles} />
    </div>

    <p class="how">
      Hold one banana in even light so it fills a good part of the frame. Press
      Measure and turn it slowly for five seconds; at least six views must show
      it. Each Measure is saved to Saved readings. Up to {MAX_PHOTOS} photos can
      be uploaded at once.
    </p>
  </section>

  <section class="readout panel" aria-live="polite" aria-label="Result">
    <Readout />
  </section>
</main>

{#if app.cfg}
  <section class="stages panel" aria-label="Ripeness stages">
    {#each app.cfg.stages as s (s)}
      <div class="st">
        <i style="background:{app.cfg.colours[s]}"></i>
        <b>{s}</b>
      </div>
    {/each}
  </section>
{/if}

<style>
  .grid {
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
    gap: var(--s-4);
    align-items: start;
  }
  .panel { padding: var(--s-4); }

  .head { display: flex; align-items: center; justify-content: space-between; gap: var(--s-3); margin-bottom: var(--s-3); }
  h2 { font-size: 15px; }
  .head select { max-width: 60%; }

  .view {
    position: relative;
    aspect-ratio: 4 / 3;
    background: var(--video);
    border-radius: var(--r-sm);
    overflow: hidden;
  }
  video, canvas {
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover;
    transform: scaleX(-1);          /* the live view and a frozen frame are mirrored, like a selfie */
  }
  canvas.photo { object-fit: contain; transform: none; background: var(--video); }
  canvas.overlay { object-fit: fill; transform: none; pointer-events: none; }
  .hidden { display: none; }
  .state {
    position: absolute; top: var(--s-2); left: var(--s-2);
    padding: 2px 8px; border-radius: var(--r-sm);
    background: rgba(0, 0, 0, .6); color: #fff;
    font-size: 12px; font-weight: 500;
  }
  .note {
    position: absolute; inset: 0;
    display: flex; align-items: center; justify-content: center;
    padding: var(--s-6); text-align: center;
    color: #C9CBCE; font-size: 14px;
  }
  .mbar { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: rgba(255, 255, 255, .15); }
  .mbar div { height: 100%; background: #fff; transition: width .25s linear; }

  .actions { display: grid; grid-template-columns: repeat(3, 1fr); gap: var(--s-2); margin-top: var(--s-3); }
  .how { margin-top: var(--s-3); font-size: 13.5px; color: var(--muted); max-width: 68ch; }

  .readout { min-height: 100%; }

  .stages {
    margin-top: var(--s-4);
    display: grid; grid-template-columns: repeat(4, 1fr); gap: var(--s-4);
  }
  .st { display: flex; gap: var(--s-2); align-items: center; }
  .st i { flex: 0 0 auto; width: 12px; height: 12px; border-radius: 2px; }
  .st b { font-weight: 600; font-size: 14px; }

  @media (max-width: 940px) {
    .grid { grid-template-columns: 1fr; }
    .stages { grid-template-columns: repeat(2, 1fr); }
  }
  @media (max-width: 400px) {
    .actions { grid-template-columns: 1fr; }
  }
</style>
