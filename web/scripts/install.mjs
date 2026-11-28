// Copies the built page to the app folder, where server.py serves it as "/".
import { copyFileSync, readFileSync, statSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const web = dirname(dirname(fileURLToPath(import.meta.url)));
const src = join(web, "dist", "index.html");
const dst = join(web, "..", "index.html");
const html = readFileSync(src, "utf8");

// Offline rule: the page must not LOAD anything remote. These are the ways a
// page loads something; plain text that happens to contain a URL (Svelte's
// error messages link to svelte.dev) is never fetched and is allowed.
const loaders = [
  /\b(?:src|href|action|poster)\s*=\s*["']?\s*(?:https?:)?\/\/[^"'\s>]+/gi,   // HTML attributes
  /url\(\s*["']?\s*(?:https?:)?\/\/[^)"']+/gi,                               // CSS url()
  /@import\s+["']?(?:url\()?\s*["']?(?:https?:)?\/\//gi,                     // CSS @import
  /\bimport\s*\(\s*["'`](?:https?:)?\/\//gi,                                 // dynamic import()
  /\bfetch\s*\(\s*["'`](?:https?:)?\/\//gi,                                  // fetch("https://…")
];
const found = loaders.flatMap(re => html.match(re) || [])
  .filter(m => !/\/\/www\.w3\.org\//.test(m));
if (found.length) {
  console.error("Refusing to install: the page would load remote files:\n  " + [...new Set(found)].join("\n  "));
  process.exit(1);
}
copyFileSync(src, dst);
console.log(`Installed ${dst} (${(statSync(dst).size / 1024).toFixed(0)} KB)`);
