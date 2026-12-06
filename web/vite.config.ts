import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Content-Security-Policy for the built page. The only remote origins are Google Fonts (a stylesheet and the font files); the page
// works without them (system-font fallbacks). Nothing is fetched by script, so connect-src and the rest are 'none'.
// script-src and style-src are 'self' here (the multi-file dist). scripts/inline.mjs relaxes exactly those two
// to 'unsafe-inline' for the single-file copy, because inlined code cannot be matched by 'self'.
// No eval, no frames, no forms.
const CSP = [
  "default-src 'none'",
  "script-src 'self'",
  "style-src 'self'",
  "font-src 'none'",
  "img-src 'self' data:",
  "connect-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

function csp(): Plugin {
  return {
    name: "nightwatch-csp",
    apply: "build",
    transformIndexHtml: {
      order: "post",
      handler: (html) => html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP}">`),
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss(), csp()],
  build: {
    target: "es2022",
    cssCodeSplit: false,
    sourcemap: false,
    modulePreload: { polyfill: false },
    assetsInlineLimit: 0,
  },
});
