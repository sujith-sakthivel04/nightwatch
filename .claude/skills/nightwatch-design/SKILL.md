---
name: nightwatch-design
description: Visual, motion and copy rules for NightWatch UIs (the React showcase in web/, the single-file showcase, the operator console, docs screenshots). Use before changing any HTML/CSS/JS/TSX under web/, frontend/ or nightwatch/console_static/.
---

# NightWatch design system: "white studio"

The product's job is to be trusted before a fix ships. The page should feel like a gallery wall under studio light: pure white, crisp black type, hairlines, one faint dot matrix, and motion that behaves like physical objects (springs), never spectacle. Never: neon, glow, gradient text, dark "hacker" themes, emoji as icons, bounce for its own sake.

Scope: these rules are fully applied in `web/` (the React showcase). `frontend/site.html` and `nightwatch/console_static/` still use the older cool-grey tokens (`#f6f7f5` paper, `#15181a` ink). Move them to the palette below when you next touch them; do not mix the two palettes on one page.

## Tokens (CSS variables, defined in web/src/styles.css `@theme` and `:root`)
| name | value | use |
|---|---|---|
| --paper | #ffffff | the canvas. Pure white, never off-white |
| --paper-2 | #f5f5f5 | hover fills and quiet fills only. Bands are not filled with it |
| --ink | #0a0a0a | text, primary buttons, the one inverted panel, wireframes |
| --ink-2 | #5b6268 | secondary text, notes (at least 4.5:1 on white) |
| --rule | #eaeaea | all hairlines: `1px solid var(--color-rule)` |
| --dots | `radial-gradient(#e5e5e5 1px, transparent 1px)` | the dot matrix (20px grid) |
| --ok | #1f5c54 | verified (verdigris) |
| --bad | #a5392b | refused, failed, wrong charge (brick) |
| --warn | #7a5a14 | escalated-but-missed, caution |
| --focus | #1a4fd1 | focus ring only |
| --on-ink-2 / -bad / -ok / -rule / -focus | #b4babf / #f0a193 / #7fcfc0 / #5b6268 / #9db8ff | only on the inverted panel; never on white |

Colour is never the only signal: every verdict also carries a word ("Verified by replay", "Refused", "Unsafe action", "Quarantined").

### The canvas and the dot matrix
- `body` is `#ffffff`. The `--dots` matrix (20px grid) is one `position: fixed` layer on `body::before` behind the page, so it is composited once and never repaints on scroll. **Never use `background-attachment: fixed`** (it repaints the whole background every scroll frame).
- Bands (`.s.tinted`) are transparent with a hairline above and below so the dots show through. Do not fill a band with a colour.
- Sticky or fixed surfaces that must be opaque (the nav, the scroll ruler, the pinned hero fallback) are plain `bg-paper` with a hairline. They do not carry dots.
- Structure is hairlines and white space. Elevated surfaces are the exception, and there are two kinds only: raised marks, the tooltip and the cursor pill (see Springs), and **bento cards** (`components/Bento.tsx`, `.bento` in `styles.css`): opaque `#ffffff` ceramic with **no `backdrop-filter`**, a 24px radius, three layered soft shadows, a lit top edge, and a specular sheen that follows a fine-pointer cursor (CSS variables written to the element, no re-render). Bento cards hold the hero readouts, Hostile input, Results and Applying. Do not nest them and do not put one on a section that is only prose. `tilt={deg}` adds a spring perspective tilt (used on the three role cards only; tilt cards alone get `will-change: transform` via `.bento-tilt`); both tilt and sheen need a fine pointer and motion allowed, otherwise the card is static.

## Type
- One family: system grotesque (`Segoe UI Variable Display`, `SF Pro Display`, `system-ui`). No web fonts, no external requests.
- Two display sizes, both weight 300 with tight tracking and `text-wrap: balance`: XL `clamp(3rem, 7vw, 6.5rem)` at `-0.04em` (the h1), L `clamp(2.2rem, 5.2vw, 5rem)` (statement; h2 is `clamp(2.25rem, 5vw, 4.25rem)` at `-0.04em`). Big result figures (`.fig`) keep their own `clamp(4rem, 9vw, 8rem)`.
- Body 400 at 18px, line-height 1.6, measure at most 62ch. Nothing a person must read is smaller than 14px. Decorative, `aria-hidden` labels (the cursor pill, 12px mono) are the one exception.
- Tabular figures for every number (`tabular-nums`). Monospace only for ids, digests, file paths, role names and the cursor pill.
- Sentence case. All caps only in the cursor pill labels (`INSPECT`, `EXECUTE`).

## Layout
- Left-aligned. Content column plus a 240px margin column for sources and caveats ("one run", "illustrative", file paths). Below 980px it stacks.
- Pills are for buttons, navigation, segmented controls and the cursor badge. A bordered frame is allowed for a real artifact (screenshot, report).
- The page is white throughout: the hostile-telemetry section is now two white bento cards, not an inverted panel. The `.inked` tone, the `--on-ink-*` tokens and the cursor pill's `onInk` flip are kept for a future dark surface but nothing uses them today.
- No section has more than ~120px of empty vertical space at 1440px or 90px at 390px, except where a scroll-linked sticky stage needs scroll length (Decisions: each step row is `story:min-h-[17vh]`) and the chapters below.
- Chapters: every `Section` listed in `CHAPTERS` (`Section.tsx`) is at least `100vh` tall and carries a pinned tag ("03 / 07 Results", `top: 84px`, `aria-hidden`) that releases when the next chapter begins. Only at 980px and up with motion allowed; otherwise sections are as tall as their content and the tag is `display: none`. Add a new section to `CHAPTERS` to number it.
- Numbered markers only for a real sequence.

## The tick motif
A thin vertical bar, the same mark as a request on a tape: the section divider, the scroll ruler, the loading state, the focus marker, and the "reading position" tick that slides beside the current Decisions step (a `layoutId`). Add no other decorative motif.

## The one bold element
The replay instrument: three tapes of 600 requests (broken release, control, candidate), full width, each at least 72px of marks plus 18px headroom for raised marks, with large tabular counters. The hero and the story are this same instrument; do not show the tapes twice. Keep everything else quiet so this stays the thing people remember.

## Motion
Libraries: Lenis (smooth scroll), `motion/react` / `framer-motion` (springs, `useScroll`, `layoutId`). No GSAP and no WebGL (see below). Do not add another animation or 3D library.

### Rules for every animation
- Every animation respects `prefers-reduced-motion`: the page stays complete and static, every state reachable by keyboard. `MotionConfig reducedMotion="user"` is set in `App.tsx`; custom loops (canvas, WebGL, SVG, count-ups, Lenis, the cursor) read `useReducedMotion()` themselves and either stop or jump to the end state.
- Motion never changes data, the replay state machine, the pipeline reducer or the approval reducer. Pointer and scroll effects are readouts and decoration only.
- Pointer-only effects are gated on a fine pointer and a wide viewport (`(hover: hover) and (pointer: fine)`, `min-width: 61.25rem`). Touch gets the plain page.
- Heavy loops run only while visible (`useInView`) and stop when nothing is moving.
- Decorative graphics are `aria-hidden`; the same information is always present as real text.
- Entrance animations run once (`viewport={{ once: true }}`). No looping motion except the slow dashed ring on the quarantine shield (not under reduced motion).

### Springs (the physics vocabulary)
Use springs, not fixed-duration eases, for anything that responds to a person. Reference values:
| use | spring |
|---|---|
| tab / chip / segmented indicator (`layoutId`) | `{ type: "spring", stiffness: 460, damping: 34 }` |
| small marker or tick (`layoutId`) | stiffness 420, damping 34-36 |
| button press (`whileTap={{ scale: 0.97 }}`) | stiffness 700, damping 28 |
| entrance rise (opacity 0 to 1, y 14 to 0) | stiffness 260, damping 28, stagger 0.12s |
| cursor follower | stiffness 520, damping 42, mass 0.35 |
| tape marks (per-mark, hand-integrated) | stiffness 260, damping 17 (slightly under-damped), reach 64px |
| number roll-up (`useSpring`) | stiffness 120, damping 24, mass 0.7. Over-damped: a count never shows a value it did not reach |
- Shared indicators use `layoutId` inside a `LayoutGroup` (`Choice` creates one per control, so two controls never steal each other's pill).
- Buttons that use `whileTap` also carry `.btn-tap`, which switches off the CSS `:active` scale so the press is not applied twice. Use `TapButton` in `Apply.tsx` (or copy it) rather than a bare `motion.button`.
- Draw-on SVG (shield, checkmarks, chain lines, loop arrow) uses `pathLength` 0 to 1, 0.3-0.9s `easeOut`.

### Smooth scroll (Lenis)
`SmoothScroll` (`web/src/lib/smooth-scroll.tsx`) wraps the app. It drives the real window scroll (no transforms, no scroll lock) and forwards each tick to `ScrollTrigger.update`, so sticky stages and the hero pin keep working. It is off under reduced motion. Keep `html.lenis` / `.lenis-smooth` rules in `styles.css`; native `scroll-behavior: smooth` must not fight it. Read scroll position from `window.scrollY` or `useScroll`, never from a custom scroller.

### `<PrecisionCursor />` (`web/src/components/PrecisionCursor.tsx`)
- A 14px hairline ring follows the mouse on a spring. Over an interactive element it grows into an ink pill with a label. The native cursor is never hidden. It takes no pointer events and no focus. Not rendered for touch or reduced motion.
- Labels come from `data-cursor="LABEL"` on the element (nearest ancestor wins). Plain `a[href]`, `button`, `[role=radio|tab]`, `input[type=range]` and `summary` default to `OPEN`.
- Label vocabulary: `INSPECT` for data you can read closer (tape canvases, benchmark rows), `EXECUTE` for the action that changes the simulated runtime, `SIMULATE` for the failure scenarios beside it. Keep labels to one short uppercase verb. Add a new label only when the action is genuinely different.
- Inside `.inked` the pill inverts (white pill, ink text). If you add another dark surface, extend `badgeFor` rather than hard-coding colours.
- Put `data-cursor` on the interactive element itself, never on a wrapper that also contains links.

### Tape marks and the tooltip (`Tapes.tsx`, `lib/draw.ts`)
- 600 marks per tape, drawn on Canvas 2D. The spring state is a `Float32Array` per arm, integrated in a single rAF loop that stops when settled. A raised mark rises up to 14px, widens, grows 22% and casts a soft shadow; raised marks are drawn last. Colours come from the CSS tokens via `readPalette()`.
- The tooltip is one of only two kinds of surface that keep real glass (the other is a floating HUD pill such as the chapter tag): `bg-white/75 backdrop-blur-md border border-white/60 shadow-lg` (the `GLASS` constant in `Tapes.tsx`). Blur is never allowed on large, full-width or scrolling containers or on anything over the 3D canvas that is bigger than a pill. The tooltip is `aria-hidden`, `pointer-events-none`, 14px text, and written imperatively (`TipOverlay` + `TipApi`: `textContent` and `style.transform`, no React state).
- Honesty: the recorded run keeps per-arm totals and p95, not a row per request. The tooltip therefore shows the request number, status, ledger result and the arm's p95, and says per-request latency is not recorded and which mark failed is illustrative. Never invent a per-request latency. If per-request data is ever recorded, change the data export first, then the tooltip.
- Counters (`Fig` / `Roll`) roll up from 0 on first view and on every value change, in `tabular-nums`.

### Surfaces: ceramic, chrome, glass (`styles.css`)
Every container is one of three physical materials. Plain bordered boxes and flat fills are not used.
- `.surface-ceramic` (also what `Bento` renders): `#FFFFFF`, `1px solid rgba(0,0,0,.07)`, `0 1px 2px rgba(0,0,0,.04), 0 12px 32px -8px rgba(0,0,0,.07)`, `inset 0 1px 0 #FFF`, 20px radius, no blur. Default for cards and modules. A cursor-tracking specular spotlight uses `--mx`/`--my`, written once per frame inside `requestAnimationFrame` (never per pointer event). Tilt cards (`tilt`) turn with a spring, transform only, `perspective(900px)`, and only with a fine pointer and motion allowed.
- `.surface-chrome`, `.badge-chrome`, `.plate-chrome`: brushed-metal gradient `linear-gradient(135deg,#F4F4F6,#FFF 35%,#E2E4E9 50%,#F8F8FA 65%,#D8DCE3)` with a `1px solid #C8CDD6` edge. Used for bezels around instruments (hero stage, console screenshot, postmortem), section badges, keycard header plates and hardware controls.
- `.surface-glass`: `rgba(255,255,255,.72)`, `blur(16px) saturate(180%)`, `1px solid rgba(255,255,255,.85)`. Only on the sticky nav, floating HUDs over the hero stage and the inspector tooltip. Never on big or scrolling content.
- `.well`, `.well-screen`: recessed machined wells (`#F6F7F9`, inset shadow) for metrics, hashes and instrument screens. `.keycap` / `.keycap-down` is the mechanical key switch on a keycard.
- Section pacing: sections are only as tall as their content. Never reintroduce `min-height: 100vh` on sections; each section opens with a `.badge-chrome` (not a pinned tag).

### Hero stage and cores: Canvas 2D only
- **No 3D library.** `three`, `@react-three/*` and GSAP were removed to keep the JS bundle under 200 KB gzipped (it is about 160 KB). Do not add them back; a new effect must fit in Canvas 2D, CSS or Motion.
- `components/IsoStage.tsx`: 600 monoliths per tape drawn in oblique isometric on one `<canvas>` (about 4 KB of code). Heights are springs in a `Float32Array`; the loop stops when everything is at rest and when off-screen. Hover names the slab (imperative `TipOverlay`), a click pins it, the pointer sends a wave through nearby slabs. Under reduced motion there is no wave and heights snap. No React state from the pointer or the frame loop.
- `components/VerificationCore.tsx` (Decisions): a ceramic core with chrome ring, probes and wireframe frames, projected by hand on a 2D canvas, driven by `useScroll` progress. Same rules: illustration only, no data, `aria-hidden`.
- The hero stage is a chrome bezel around a `.well-screen`, with glass HUDs over it. Every figure is real text in `ArmReadouts`; the key (`Legend3D`) and the illustrative-positions note stay on screen.
- Scroll story: `Hero.tsx` reads `window.scrollY` in a rAF-throttled listener (no scroll library) to move a marker through recorded data. It never locks scroll.

### Rendering budget (every canvas and pointer effect)
- Canvases cap `devicePixelRatio` at 2, pause when off-screen (`IntersectionObserver`) and stop their loop when nothing moves.
- Frame loops and pointer handlers set no React state. Pointer position and spring state live in refs and typed arrays; DOM readouts are written imperatively. State is touched only when a discrete value changes (the cursor label).
- Pointer proximity is computed with maths, never by hit-testing 600 elements.
- CSS: no `background-attachment: fixed` (the dot matrix is one fixed `body::before` layer), no `backdrop-filter` except `.surface-glass`, `will-change` only on elements that actually animate.

## Honesty rules for anything shown
- Numbers come from files in the repo (`web/src/data.json` built from `frontend/data/`, `incidentbench/results/*/rows.jsonl`, `docs/EXAMPLE_POSTMORTEM.md`, `docs/console.png`). Never type a result by hand.
- If a visual is illustrative (where failures fall on a tape, the 3D core, the shield), say so in the margin note, caption or tooltip.
- Show losses and "not run" rows. Say "one run" where a result is one sample.
- The runtime is simulated. Any screen that offers Execute must say so.

## Security rules (tests enforce some of these)
- Untrusted text (telemetry labels, model output, incident data, report text) is only ever set with `textContent` (in React: as a text node). Never `innerHTML`, `insertAdjacentHTML` or template strings that build markup from data. Hostile strings are also what the SHA-256 is computed over, never executed.
- Inlined JSON must have `</` escaped. No external fonts, scripts, images or analytics. Do not loosen the CSP in `vite.config.ts`; style and script are `'self'` (relaxed to `'unsafe-inline'` only in the single-file copy by `scripts/inline.mjs`). Set dynamic styles through React/Motion (CSSOM), not by writing `style="..."` markup or `setAttribute("style")`.
- The console keeps its CSP.

## Quality floor
- Visible keyboard focus (2px `--focus` ring), skip link, real `<button>`s, labelled controls (segmented controls and toggle chips, not native checkboxes or selects), `aria-live` only on regions that change on user action.
- Works at 390px with no horizontal scroll; tables scroll inside a wrapper.
- Contrast: all text at least 4.5:1 on the surface it sits on. Hairlines (`#eaeaea`) and dots are decorative and exempt; do not use them to carry meaning.
- Hover-only information must also be reachable another way (the tape tooltip's facts are in the canvas `aria-label` counts and the surrounding text).

## Where things live
- `web/`: the React showcase (Vite, Tailwind v4, Motion, Lenis; Canvas 2D for the stage). Data from `web/scripts/export-data.mjs`. `npm run build` runs data export, `tsc --noEmit`, `vite build` and the single-file inline step.
- Key files: `src/styles.css` (tokens, canvas, cursor, `.bento-tilt`, `.btn-tap`, `.chip-slide`), `src/lib/smooth-scroll.tsx`, `src/components/PrecisionCursor.tsx`, `Tapes.tsx` + `lib/draw.ts`, `VerificationCore.tsx`, `Pipeline.tsx`, `Hostile.tsx` + `QuarantineShield.tsx`, `Apply.tsx`, `Controls.tsx` (`Choice`).
- `frontend/site.html` and `frontend/build_site.py` (single-file page) and `frontend/template.html` (older decision-card page) are legacy and not yet on the white palette.
- Operator console: `nightwatch/console_static/` (apply the same tokens; keep `textContent`-only rendering).

## Before finishing a UI change
1. `npm run build` in `web/` must pass with no TypeScript or Vite errors.
2. Open at 1440px and 390px, Tab through it, and try `prefers-reduced-motion`.
3. Check `pytest tests\test_console.py` for console changes.
4. Check the console for CSP errors on the built (not dev) page.
5. Take one thing off the page that does not earn its place.

## Stage depth, keyboard inspection, reduced motion (final polish)

- **Slab shading (`IsoStage.tsx`)**: each slab is a front face, a darker right half-strip, an extruded right side face (`rgba(10,14,20,.2+)`), a cap polygon and a 1px specular rim `rgba(255,255,255,.85)` on the top-front bevel (only when taller than 4px). Each reached slab stamps one pre-rendered radial contact-shadow sprite on the floor. Build sprites in `fit()`, never per frame. The Decisions core (`VerificationCore.tsx`) uses the same light: lit upper left, shaded right, rim arc, ring with offset shadow stroke.
- **Off-screen = 0% CPU**: both canvases stop their rAF when an `IntersectionObserver` / `useInView` says they are off-screen, and restart through `wake()`.
- **Keyboard inspection**: the stage canvas is `tabIndex={0}`, `role="application"`, with a descriptive `aria-label`. ArrowLeft/Right move the cursor by 1 (Shift: 10), ArrowUp/Down change tape, Home/End jump, Escape unpins, blur clears a keyboard-owned pin. The glass tooltip follows, and a visually hidden `role="status" aria-live="polite"` region announces the request through `describeRequest`. Focus ring: `outline-none focus-visible:outline-solid focus-visible:outline-2 focus-visible:outline-focus` (the `outline-solid` is required: `outline-none` sets the shared style variable, and without it the ring never draws).
- **Reduced motion**: `MotionConfig reducedMotion="user"`, Lenis off, no PrecisionCursor, no card tilt, stage heights snap with no pointer wave, core drawn still, and a CSS `@media (prefers-reduced-motion: reduce)` block removes surface transitions and `will-change`.
