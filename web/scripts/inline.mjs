// Turns web/dist (multi-file) into one self-contained HTML file: web/dist/nightwatch-showcase.html.
// It inlines the built script and stylesheet, and relaxes script-src / style-src from 'self' to 'unsafe-inline' in the
// meta CSP (inlined code cannot match 'self'). Everything else in the policy stays: Google Fonts is the only remote origin, and nothing is fetched by script.
// The multi-file dist keeps the strict policy but needs a web server (browsers block module scripts on file://).
// The single file opens from disk.
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const dist = resolve(dirname(fileURLToPath(import.meta.url)), "..", "dist");
const indexPath = join(dist, "index.html");
if (!existsSync(indexPath)) {
  console.error("inline: run `vite build` first (no dist/index.html)");
  process.exit(1);
}
let html = readFileSync(indexPath, "utf8");

const read = (ref) => {
  const p = join(dist, ref.replace(/^\.\//, "").replace(/^\//, ""));
  if (!existsSync(p)) throw new Error("inline: referenced file missing: " + ref);
  return readFileSync(p, "utf8");
};
// A script body must not contain "</script" or "<!--", or the HTML parser would end or alter the element.
const safeScript = (s) => s.replace(/<\/script/gi, "<\\/script").replace(/<!--/g, "<\\!--");
const safeStyle = (s) => s.replace(/<\/style/gi, "<\\/style");

// The page refers to the console screenshot as "./console.png" (it is a file in public/, not part of the JS). A single file has
// no neighbours to load it from, so the string is swapped for a data: URI of the same bytes. img-src already allows data:.
const shotPath = join(dist, "console.png");
const shotUri = existsSync(shotPath) ? "data:image/png;base64," + readFileSync(shotPath).toString("base64") : null;
const withShot = (js) => (shotUri ? js.replace(/(["'`])\.\/console\.png\1/g, () => JSON.stringify(shotUri)) : js);

let scripts = 0;
let styles = 0;
html = html.replace(/<script\b[^>]*\bsrc="([^"]+)"[^>]*><\/script>/g, (_m, src) => {
  scripts++;
  return `<script type="module">${safeScript(withShot(read(src)))}</script>`;
});
// no remote origins: stylesheets and scripts are inlined, fonts are system stacks
html = html.replace(/<link\b[^>]*\brel="stylesheet"[^>]*\bhref="([^"]+)"[^>]*>/g, (m, href) => {
  styles++;
  return `<style>${safeStyle(read(href))}</style>`;
});
// <link ... href=...> may list rel after href; handle that order too.
html = html.replace(/<link\b[^>]*\bhref="([^"]+\.css)"[^>]*>/g, (m, href) => {
  styles++;
  return `<style>${safeStyle(read(href))}</style>`;
});
html = html.replace("script-src 'self'", "script-src 'unsafe-inline'").replace("style-src 'self'", "style-src 'unsafe-inline'");

if (/\s(?:src|href)="(?:https?:)?\/\/(?!fonts\.(?:googleapis|gstatic)\.com)/i.test(html)) throw new Error("inline: found a remote reference in the output");
const out = join(dist, "nightwatch-showcase.html");
writeFileSync(out, html);
console.log(`inline: wrote ${out} (${(html.length / 1024).toFixed(1)} KB, ${scripts} script, ${styles} style)`);
