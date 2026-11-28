<script lang="ts">
  import { Check, CircleAlert, Info, LoaderCircle, TriangleAlert } from "@lucide/svelte";
  import { app, GOOD_AGREEMENT } from "../lib/app.svelte";
  import { LOW_CONFIDENCE, consistency, photoHints, plural, range, tcol } from "../lib/logic";

  const SOURCE = { live: "Live", measured: "Measured", frozen: "Frozen", photo: "Photo" };

  function sayMeasuring(pct: number) {
    return pct < 30 ? "Show the first side" : pct < 65 ? "Now turn it slowly" : "Keep turning: show the other side";
  }
</script>

{#if app.panel.kind === "status"}
  {@const p = app.panel}
  <div class="status {p.tone}" role={p.tone === "error" ? "alert" : undefined}>
    <span class="ico">
      {#if p.tone === "busy"}<LoaderCircle size={18} class="spin" />
      {:else if p.tone === "warn"}<TriangleAlert size={18} />
      {:else if p.tone === "error"}<CircleAlert size={18} />
      {:else}<Info size={18} />{/if}
    </span>
    <div>
      <h3>{p.title}</h3>
      <p>{p.body}</p>
    </div>
  </div>

{:else if app.panel.kind === "measuring"}
  {@const p = app.panel}
  <div class="status busy">
    <span class="ico"><LoaderCircle size={18} class="spin" /></span>
    <div>
      <h3>Measuring: {sayMeasuring(p.pct).toLowerCase()}</h3>
      <div class="mbar"><div style="width:{p.pct.toFixed(0)}%"></div></div>
      <p class="num small">{plural(p.n, "view")} collected</p>
      <p>Turn it so every side is seen, the way each specimen-day was photographed from six angles in the study.</p>
    </div>
  </div>

{:else if app.cfg}
  {@const p = app.panel}
  {@const r = p.r}
  {@const cfg = app.cfg}
  {@const clash = consistency(cfg, r.stage, r.days)}
  {@const hints = photoHints(r)}
  {@const rg = range(r)}

  <div class="top">
    <div>
      <div class="label">Result</div>
      <div class="stage" style="color:{tcol(r.stage)}">{r.stage}</div>
    </div>
    <div class="cert" title="How sure EfficientNet-B0 is about this banana. This is not its 5-fold cross-validation accuracy.">
      <div class="label">Confidence</div>
      <div class="mono certv">{Math.round(r.conf * 100)}%</div>
    </div>
  </div>

  <div class="scale" aria-hidden="true">
    {#each cfg.stages as s, k (s)}
      {@const i = cfg.stages.indexOf(r.stage)}
      <div class="seg">
        <i style="background:{cfg.colours[s]};opacity:{k === i ? 1 : k < i ? 0.45 : 0.15}"></i>
        <span style={k === i ? `color:${tcol(s)};font-weight:600` : ""}>{s}</span>
      </div>
    {/each}
  </div>

  <hr />

  <div class="label">Shelf life</div>
  {#if r.stage === "Spoilage"}
    <div class="spoiled" style="color:{tcol('Spoilage')}">Already spoiled</div>
  {:else if r.days == null}
    <p class="muted">Not available for this model.</p>
  {:else}
    {#if r.days < 1}
      <div class="spoiled" style="color:var(--ink)">Under 1 day</div>
    {:else}
      {@const head = String(Math.round(r.days))}
      <div class="days"><span class="mono">{head}</span> {head === "1" ? "day" : "days"}</div>
    {/if}
    {#if rg}<p class="muted">typical range <span class="num">{Math.round(rg.lo)}–{Math.round(rg.hi)}</span> days</p>{/if}
  {/if}

  <hr />

  <div class="label">Stage probabilities</div>
  <div class="probs">
    {#each cfg.stages as s (s)}
      {@const v = r.probs[s] || 0}
      <span>{s}</span>
      <div class="track"><div style="width:{Math.max(v * 100, 1).toFixed(1)}%;background:{s === r.stage ? cfg.colours[s] : 'var(--line-strong)'}"></div></div>
      <span class="num pct">{Math.round(v * 100)}%</span>
    {/each}
  </div>

  {#if r.conf < LOW_CONFIDENCE || clash || hints.length || p.turned}
    <ul class="notices">
      {#if r.conf < LOW_CONFIDENCE}
        <li><TriangleAlert size={15} /><span>Low confidence. Move closer or into better light.</span></li>
      {/if}
      {#if clash}
        <li class="clash"><TriangleAlert size={15} /><span>
          Stage and shelf life disagree.
          {#if clash.fits}{plural(clash.days, "day")} is typical of <b>{clash.fits}</b>.{/if}
          {clash.stage} is usually {clash.p10}–{clash.p90} days. Measure again.
        </span></li>
      {/if}
      {#each hints as h}<li><Info size={15} /><span>{h}</span></li>{/each}
      {#if p.turned}
        <li><Info size={15} /><span>The banana hardly moved, so only one side was seen. For a fairer reading, turn it slowly during Measure and measure again.</span></li>
      {/if}
    </ul>
  {/if}

  {#if p.agree}
    <p class="agree" class:good={p.agree.same / p.agree.n >= GOOD_AGREEMENT}>
      {`${p.agree.same} of ${p.agree.n} ${p.agree.unit} agreed` + (p.agree.unit === "views" ? ` · ${Math.round(p.agree.same / p.agree.n * 100)}%` : "")}
    </p>
  {/if}

  {#if p.save.state === "offer"}
    <button class="btn sm save" type="button" onclick={() => app.savePhoto()}>Save this reading</button>
  {:else if p.save.state === "saving"}
    <p class="saved muted">Saving…</p>
  {:else if p.save.state === "saved"}
    <p class="saved"><Check size={15} /><span>Saved as reading #{app.numberOf(p.save.id)} · <a href="#/saved">View</a></span></p>
  {:else if p.save.state === "failed"}
    <p class="saved bad"><CircleAlert size={15} /><span>{p.save.message}</span></p>
  {/if}

  {#if p.source === "measured" && app.kept}
    <p class="next"><Info size={15} /><span>This is the last measurement. The box on the camera is live: show the next banana and press Measure again.</span></p>
  {/if}

  <p class="foot">{[
    SOURCE[p.source],
    p.source === "live" && p.fps != null ? `${p.fps.toFixed(0)} fps` : null,
    p.source === "measured" && p.count ? plural(p.count, "view") : null,
    p.source === "photo" && p.count ? plural(p.count, "image") : null,
    p.model,
  ].filter(Boolean).join(" · ")}</p>
{/if}

<style>
  .label { font-size: 13px; font-weight: 500; color: var(--muted); }
  .muted { color: var(--muted); font-size: 14px; }
  .small { font-size: 13px; color: var(--muted); }
  hr { border: 0; border-top: 1px solid var(--line); margin: var(--s-4) 0; }

  /* status */
  .status { display: flex; gap: var(--s-3); align-items: flex-start; }
  .status .ico { flex: 0 0 auto; display: flex; padding-top: 1px; color: var(--muted); }
  .status.warn .ico { color: var(--caution); }
  .status.error .ico, .status.error h3 { color: var(--danger); }
  .status h3 { font-size: 15px; font-weight: 600; line-height: 1.4; }
  .status p { margin-top: var(--s-1); font-size: 14px; color: var(--ink-2); }
  .status :global(.spin) { animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .mbar { margin-top: var(--s-3); height: 4px; background: var(--sunken); border-radius: 2px; overflow: hidden; }
  .mbar div { height: 100%; background: var(--ink); transition: width .25s linear; }

  /* result */
  .top { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--s-4); }
  .stage { font-size: 40px; font-weight: 500; line-height: 1.1; letter-spacing: -0.01em; margin-top: 2px; }
  .cert { text-align: right; }
  .certv { font-size: 28px; font-weight: 500; line-height: 1.2; margin-top: 2px; }

  .scale { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; margin-top: var(--s-4); }
  .seg i { display: block; height: 6px; border-radius: 1px; }
  .seg span { display: block; margin-top: 6px; font-size: 12.5px; color: var(--muted); }

  .days { margin-top: 2px; font-size: 15px; color: var(--ink-2); }
  .days .mono { font-size: 40px; font-weight: 500; line-height: 1.15; color: var(--ink); }
  .spoiled { font-size: 22px; font-weight: 500; margin-top: 2px; }

  .probs {
    display: grid; grid-template-columns: auto 1fr auto; align-items: center;
    column-gap: var(--s-3); row-gap: var(--s-2); margin-top: var(--s-2); font-size: 14px;
  }
  .track { height: 6px; background: var(--sunken); border-radius: 1px; overflow: hidden; }
  .track div { height: 100%; }
  .pct { text-align: right; min-width: 4ch; font-size: 13.5px; }

  .notices { list-style: none; margin: var(--s-4) 0 0; padding: 0; display: grid; gap: var(--s-2); }
  .notices li { display: flex; gap: var(--s-2); align-items: flex-start; font-size: 14px; color: var(--ink-2); }
  .notices li :global(svg) { flex: 0 0 auto; margin-top: 3px; color: var(--caution); }
  .notices li.clash { padding: var(--s-2) var(--s-3); border-left: 2px solid var(--caution); background: var(--sunken); }

  .agree { margin-top: var(--s-4); font-size: 14px; font-weight: 500; color: var(--caution); }
  .agree.good { color: var(--ok); }

  .save { margin-top: var(--s-3); }
  .saved { display: flex; align-items: center; gap: 6px; margin-top: var(--s-3); font-size: 14px; }
  .saved :global(svg) { color: var(--ok); }
  .saved.bad, .saved.bad :global(svg) { color: var(--danger); }

  .next { display: flex; gap: var(--s-2); align-items: flex-start; margin-top: var(--s-3); font-size: 13.5px; color: var(--muted); }
  .next :global(svg) { flex: 0 0 auto; margin-top: 2px; }
  .foot { margin-top: var(--s-4); padding-top: var(--s-3); border-top: 1px solid var(--line); font-size: 12.5px; color: var(--muted); }
</style>
