<script lang="ts">
  import { Moon, Sun } from "@lucide/svelte";
  import logo from "../assets/logo.png";
  import { app, type Page } from "../lib/app.svelte";

  const links: { page: Page; label: string }[] = [
    { page: "measure", label: "Measure" },
    { page: "saved", label: "Saved readings" },
    { page: "about", label: "About" },
  ];
</script>

<header class="header">
  <a class="brand" href="#/measure" aria-label="Cavendish, go to Measure">
    <img src={logo} alt="" width="26" height="26" />
    <span>Cavendish</span>
  </a>

  <nav aria-label="Pages">
    {#each links as l (l.page)}
      <a href="#/{l.page}" aria-current={app.page === l.page ? "page" : undefined}>
        {l.label}
        {#if l.page === "saved"}
          <span class="count num" aria-label="{app.readings.length} saved">{app.readings.length}</span>
        {/if}
      </a>
    {/each}
  </nav>

  <div class="right">
    <button class="btn quiet sm icon" type="button" onclick={() => app.toggleTheme()}
            aria-label={app.theme === "light" ? "Switch to dark mode" : "Switch to light mode"}
            title="Light or dark mode">
      {#if app.theme === "light"}<Moon size={16} />{:else}<Sun size={16} />{/if}
    </button>
  </div>
</header>

<style>
  .header {
    display: flex;
    align-items: center;
    gap: var(--s-5);
    height: 60px;
    margin-bottom: var(--s-5);
    border-bottom: 1px solid var(--line);
  }
  .brand {
    display: flex; align-items: center; gap: 10px;
    color: var(--ink); text-decoration: none;
    font-weight: 600; font-size: 16px;
  }
  .brand img { display: block; }
  nav { display: flex; gap: var(--s-1); align-self: stretch; }
  nav a {
    display: flex; align-items: center; gap: var(--s-2);
    padding: 0 var(--s-3);
    color: var(--muted); text-decoration: none; font-size: 14px; font-weight: 500;
    border-bottom: 2px solid transparent;
    margin-bottom: -1px;
  }
  nav a:hover { color: var(--ink); }
  nav a[aria-current="page"] { color: var(--ink); border-bottom-color: var(--ink); }
  .count {
    min-width: 20px; padding: 0 6px;
    border-radius: 999px; background: var(--sunken); border: 1px solid var(--line);
    font-size: 11.5px; line-height: 18px; text-align: center; color: var(--ink-2);
  }
  .right { margin-left: auto; display: flex; align-items: center; gap: var(--s-3); }
  .icon { width: 32px; padding: 0; color: var(--ink-2); }

  @media (max-width: 760px) {
    .header { flex-wrap: wrap; height: auto; padding: var(--s-3) 0 0; row-gap: var(--s-2); }
    nav { order: 3; width: 100%; height: 40px; }
  }
  @media (max-width: 400px) {
    nav a { padding: 0 var(--s-2); }
  }
</style>
