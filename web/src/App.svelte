<script lang="ts">
  import Header from "./components/Header.svelte";
  import MeasurePage from "./components/MeasurePage.svelte";
  import SavedPage from "./components/SavedPage.svelte";
  import AboutPage from "./components/AboutPage.svelte";
  import { app } from "./lib/app.svelte";
</script>

<div class="shell">
  <Header />

  <!-- The Measure page stays mounted on the other pages, so the camera keeps
       running and coming back is instant; predictions pause meanwhile. -->
  <div class="page" hidden={app.page !== "measure"}><MeasurePage /></div>
  {#if app.page === "saved"}<div class="page"><SavedPage /></div>{/if}
  {#if app.page === "about"}<div class="page"><AboutPage /></div>{/if}

  <footer class="footer">
    {"Runs entirely on this computer" + (app.cfg ? ` · ambient ${app.cfg.temp}` : "")}
  </footer>
</div>

<style>
  .shell {
    max-width: 1240px;
    margin: 0 auto;
    padding: 0 var(--s-5) var(--s-5);
  }
  .page:not([hidden]) { animation: fade .15s ease-out; }
  @keyframes fade { from { opacity: 0; } to { opacity: 1; } }
  .footer {
    margin-top: var(--s-6);
    padding-top: var(--s-4);
    border-top: 1px solid var(--line);
    font-size: 13px;
    color: var(--muted);
  }
  @media (max-width: 620px) {
    .shell { padding: 0 var(--s-4) var(--s-4); }
  }
</style>
