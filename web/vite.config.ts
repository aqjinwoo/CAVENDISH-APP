import { defineConfig } from "vite";
import { svelte } from "@sveltejs/vite-plugin-svelte";
import { viteSingleFile } from "vite-plugin-singlefile";

// The build is ONE self-contained index.html (JS, CSS, fonts, icons, logo inlined), so
// server.py can keep serving "/" from the file on disk and nothing is ever fetched
// from the internet. Output goes to web/dist; scripts/install.mjs then copies it to
// the app folder. outDir is never the app folder itself: Vite empties its outDir.
const API = "http://127.0.0.1:7860";

export default defineConfig({
  plugins: [svelte(), viteSingleFile()],
  build: { outDir: "dist", emptyOutDir: true, target: "es2020" },
  server: {
    // `npm run dev` with the launcher running: the API calls go to server.py.
    // server.py refuses a foreign Host or Origin, so both are rewritten.
    proxy: {
      "/api": { target: API, changeOrigin: true,
        configure: p => p.on("proxyReq", r => r.removeHeader("origin")) },
      "/readings": { target: API, changeOrigin: true },
    },
  },
});
