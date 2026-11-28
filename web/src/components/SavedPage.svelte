<script lang="ts">
  import { Download, X } from "@lucide/svelte";
  import Lightbox from "./Lightbox.svelte";
  import { app } from "../lib/app.svelte";
  import { fmtShelf, fmtTime, type SortKey } from "../lib/logic";
  import type { Reading } from "../lib/api";

  const OPTIONS: [string, string][] = [
    ["time:desc", "Newest first"], ["time:asc", "Oldest first"],
    ["stage:asc", "Stage: Unripe → Spoilage"], ["stage:desc", "Stage: Spoilage → Unripe"],
    ["days:asc", "Shelf life: fewest days"], ["days:desc", "Shelf life: most days"],
    ["confidence:desc", "Confidence: highest"], ["confidence:asc", "Confidence: lowest"],
    ["agreement_pct:desc", "Agreement: highest"],
    ["id:asc", "Number: lowest"], ["id:desc", "Number: highest"],
  ];
  const COLS: { key: SortKey; label: string; num?: boolean }[] = [
    { key: "id", label: "#", num: true }, { key: "stage", label: "Stage" },
    { key: "confidence", label: "Confidence", num: true }, { key: "days", label: "Shelf life", num: true },
    { key: "agreement_pct", label: "Agreement", num: true },
    { key: "time", label: "Time", num: true },
  ];

  const colour = (s: string) => (app.cfg && app.cfg.colours[s]) || "#888";
  const ariaSort = (k: SortKey) => app.sort.key !== k ? "none" : app.sort.dir === "asc" ? "ascending" : "descending";
  const sortValue = $derived(`${app.sort.key}:${app.sort.dir}`);

  let open = $state<Reading | null>(null);
</script>

<section class="saved">
  <div class="head">
    <h1>Saved readings <span class="num n">{app.readings.length}</span></h1>
    <div class="acts">
      {#if app.readings.length >= 2}
        <label class="sortsel">
          <span class="label">Sort by</span>
          <select class="select" value={OPTIONS.some(o => o[0] === sortValue) ? sortValue : ""}
                  onchange={e => { const [k, d] = e.currentTarget.value.split(":"); app.setSort(k as SortKey, d as "asc" | "desc"); }}>
            {#if !OPTIONS.some(o => o[0] === sortValue)}<option value="" disabled>Custom</option>{/if}
            {#each OPTIONS as [v, t] (v)}<option value={v}>{t}</option>{/each}
          </select>
        </label>
      {/if}
      <a class="btn sm" href="/api/readings.csv" download><Download size={15} /> Export CSV</a>
      {#if app.readings.length}
        <button class="btn sm quiet danger" type="button" onclick={() => app.clearReadings()}>Clear all</button>
      {/if}
    </div>
  </div>

  {#if app.readingsMsg}<p class="msg" role="alert">{app.readingsMsg}</p>{/if}

  {#if app.readings.length}
    <table>
      <thead>
        <tr>
          <th><span class="sr">Image</span></th>
          {#each COLS as c (c.key)}
            <th class:num={c.num} aria-sort={ariaSort(c.key)}>
              <button type="button" onclick={() => app.clickHeader(c.key)}>
                {c.label}{#if app.sort.key === c.key}<span class="arrow" aria-hidden="true">{app.sort.dir === "asc" ? "↑" : "↓"}</span>{/if}
              </button>
            </th>
          {/each}
          <th><span class="sr">Delete</span></th>
        </tr>
      </thead>
      <tbody>
        {#each app.sorted as r (r.id)}
          {@const sh = fmtShelf(r)}
          {@const no = app.numberOf(r.id)}
          <tr>
            <td class="c-img">
              <button class="thumb" type="button" aria-label="Open the image of reading {no}" onclick={() => (open = r)}>
                <img src="/readings/{r.id}.jpg" alt="" loading="lazy" />
              </button>
            </td>
            <td class="num c-id" data-l="Reading">{no}</td>
            <td class="c-stage" data-l="Stage"><i style="background:{colour(r.stage)}"></i>{r.stage}</td>
            <td class="num" data-l="Confidence">{r.confidence == null ? "—" : Math.round(r.confidence * 100) + "%"}</td>
            <td class="num" data-l="Shelf life">{sh.head}{#if sh.range}{" "}<span class="dim">({sh.range})</span>{/if}</td>
            <td class="num" data-l="Agreement">{r.agreement_pct == null ? "—" : r.agreement_pct + "% agreed"}</td>
            <td class="num" data-l="Time">{fmtTime(r.time)}</td>
            <td class="c-del">
              <button class="btn quiet sm del" type="button" aria-label="Delete reading {no}" title="Delete"
                      onclick={() => app.deleteReading(r.id)}><X size={15} /></button>
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  {:else}
    <p class="empty">No readings yet. <a href="#/measure">Press Measure</a> to save one.</p>
  {/if}
</section>

<Lightbox bind:reading={open} />

<style>
  .head { display: flex; align-items: center; justify-content: space-between; gap: var(--s-4); flex-wrap: wrap; margin-bottom: var(--s-4); }
  h1 { font-size: 20px; display: flex; align-items: baseline; gap: var(--s-2); }
  .n { font-size: 15px; font-weight: 400; color: var(--muted); }
  .acts { display: flex; align-items: center; gap: var(--s-2); flex-wrap: wrap; }
  .sortsel { display: flex; align-items: center; gap: var(--s-2); }
  .msg { margin-bottom: var(--s-3); color: var(--danger); font-size: 14px; }

  table {
    width: 100%; border-collapse: collapse;
    background: var(--surface); border: 1px solid var(--line); border-radius: var(--r-md);
    font-size: 14px;
  }
  th {
    text-align: left; font-weight: 500; font-size: 13px; color: var(--muted);
    border-bottom: 1px solid var(--line); padding: 0;
  }
  th button {
    all: unset; box-sizing: border-box; display: block; width: 100%;
    padding: 10px var(--s-3); cursor: pointer;
  }
  th button:hover { color: var(--ink); }
  th button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  th.num button { text-align: right; }
  .arrow { margin-left: 4px; }
  td { padding: var(--s-2) var(--s-3); border-bottom: 1px solid var(--line); vertical-align: middle; }
  tbody tr:last-child td { border-bottom: 0; }
  tbody tr:hover { background: var(--hover); }
  td.num { text-align: right; white-space: nowrap; }
  .c-id { color: var(--muted); }
  .c-stage { white-space: nowrap; }
  .c-stage i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: var(--s-2); }
  .dim { color: var(--muted); }
  .c-img { width: 64px; }
  .thumb { all: unset; display: block; cursor: zoom-in; border-radius: var(--r-sm); }
  .thumb:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .thumb img { display: block; width: 52px; height: 52px; object-fit: cover; border-radius: var(--r-sm); background: var(--sunken); }
  .c-del { width: 44px; text-align: right; }
  .del { width: 32px; padding: 0; color: var(--muted); }
  .del:hover { color: var(--danger); }

  .empty {
    padding: var(--s-6); text-align: center; color: var(--muted);
    background: var(--surface); border: 1px dashed var(--line-strong); border-radius: var(--r-md);
  }

  /* phone: each reading becomes a card */
  @media (max-width: 760px) {
    table, tbody, tr, td { display: block; }
    table { border: 0; background: none; }
    thead { display: none; }
    tr {
      position: relative; display: grid; grid-template-columns: 64px 1fr;
      column-gap: var(--s-3); padding: var(--s-3);
      background: var(--surface); border: 1px solid var(--line); border-radius: var(--r-md);
      margin-bottom: var(--s-2);
    }
    tbody tr:hover { background: var(--surface); }
    td { border: 0; padding: 2px 0; grid-column: 2; text-align: left !important; }
    td.num { white-space: normal; }
    td[data-l]::before { content: attr(data-l) ": "; color: var(--muted); }
    .c-img { grid-column: 1; grid-row: 1 / span 6; }
    .c-del { position: absolute; top: var(--s-2); right: var(--s-2); width: auto; }
  }
</style>
