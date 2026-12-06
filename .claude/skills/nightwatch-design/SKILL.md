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

## Pure-white canvas, beveled crystal glass, capsule header, spec-plate footer

- **Canvas**: `html`, `body`, wrappers and `.surface-ceramic` are all `#ffffff` (no `#fafafb` tint). The only texture is the fixed `#e5e5e5` dot layer. Ceramic cards separate from the canvas with a hairline `1px solid rgba(0,0,0,.065)`, `inset 0 1px 0 #fff` and layered shadows `0 2px 4px rgba(0,0,0,.03), 0 18px 40px -12px rgba(0,0,0,.07)`. `IsoStage` has no bezel: its canvas sits on a plain white `bg-white` floor, so slabs stand on the page.
- **`.surface-glass` (beveled crystal)**: `rgba(255,255,255,.68)`, `blur(20px) saturate(210%)` (with `-webkit-` prefix), border `rgba(255,255,255,.95)`, bevel `inset 0 1px 1px #fff, inset 0 -1px 1px rgba(0,0,0,.04)`, lift `0 12px 36px -6px rgba(0,0,0,.09)`. Used only on the header capsule, hero HUDs, the inspector tooltip, `.seg` filter bars and small console callouts. Keep each glass element small.
- **Header** (`Nav.tsx`): a centred floating capsule (`top:16px`, `max-width:1120px`, radius 20px) with a `.brushed` chrome rim (`.capsule-rim`), an emerald `.led` next to the brand, a `layoutId="nav-pill"` frosted active pill, and a 1.5px scroll-progress bar on the bottom inner edge (one transform per frame, no state). It is sticky only at the `story` breakpoint and in flow below it. The old top ruler is gone (`--ruler: 0px`).
- **Footer** (`Footer.tsx`): the same capsule rim around a glass backplate with engraved `.spec-engrave` mono text, section jump `badge-chrome` pills, `.kbd` hints (`← → Inspect • Esc Unpin`) and a `keycap keycap-wide` "↑ Top" button. Specs printed there must stay true.

## Ambient light backdrop, eased scroll, docked inspector, switchboard dock

- **Ambient backdrop (`Ambient.tsx`)**: one fixed `-z-10` 192x108 canvas stretched over the viewport (the stretch is the blur), under the dot layer. Four pale pearl/silver/ice tints drift and five silver/white bands ripple, at about 30 fps. It must stay light and never muddy. Under `prefers-reduced-motion` it draws one still frame. The hero stage, sections and footer are transparent so the glass surfaces have something to refract; ceramic cards stay opaque white.
- **Eased scroll (`IsoStage.tsx`)**: the drawn replay position `pp` eases toward `live.pos` with `1 - Math.exp(-10 * dt)` (snaps when reduced motion or within 0.35). Slab reveal, shadows and the playhead line all read `pp`, so wheel ticks never step. The loop stops when settled or when the canvas is off-screen (IntersectionObserver).
- **Docked inspector**: in the hero the tooltip (`TipOverlay dock`) never follows the slab. It sits at `top-5` in the bay between the two HUD cards, `z-40`, width `min(17rem, --bay)`. The HUD card widths (`min(30rem,36vw)` left, `min(22rem,28vw)` right) and the formula in `Tapes.tsx` must change together.
- **Switchboard dock**: the hero's bottom dock is `.chrome-bezel.brushed` around `.surface-glass`. Step keys are `.switch-key` buttons in a recessed `.switchboard`, with a `layoutId="switch-pill"` sliding pill, a `.led-dot` that glows emerald on the active step and a `scale(.98)` press. The legend is a row of `.well` badges, each with a small shaded isometric `Swatch` (front, darker side, bright cap, white rim) matching the stage slabs.


## Naming and lantern mechanics (supersedes earlier names)

- **Name**: the product is **NightWatch** everywhere (nav, footer plate `NIGHTWATCH // VERIFIED-FIX REPLAY`, `<title>`, meta, result labels), matching the repository, README and console. The short-lived "LanternWatch" name is retired; do not reintroduce it. Only the Ambient mode name `lantern` remains, as a code identifier.
- **No custom cursor**: `PrecisionCursor` and every `data-cursor` attribute are gone. Use native cursors only (`pointer` on controls). Do not add a follower.
- **Beacon** (`.beacon` in `Nav.tsx`): brushed-chrome housing, amber-to-emerald core, breathing halo (`beacon-breathe`), and a `--lit` variable (0..1, set from scroll in the same rAF as the progress bar) that brightens core and halo.
- **Hero step pips**: `.led-dot` is a lantern beam: amber on steps 1-3 when active, and on step 4 `data-verdict` switches it to emerald only when the verdict is a pass, brick when refused. Never show emerald for a refusal.
- **Lantern prism** (`VerificationCore.tsx`, props `step`, `active`, `still`): five glass-and-chrome chambers (detect, localize, predict, replay, decide). The beam refracts down through them, the current chamber glows amber, earlier ones are sealed in emerald. `Pipeline.tsx` passes `picked ?? reached`: a click on a step row points the prism at it until scroll moves on.
- **Footer actuator** ("Return to surface", `.actuator`): chrome key on a spring, amber scroll-depth ring (one attribute write per frame), amber underglow on hover, `actuator-beam` rising on press, Lenis `scrollTo(0, { duration: 1.6 })` (instant under reduced motion).
- **Ambient modes**: `<Ambient mode="lantern" />` is the default (pearl plus two warm gold pools and faint gold/pink/cyan split caustic ribbons). `mode="pearl"` is the one-line rollback to the plain pearl and silver waves. Keep ribbon alphas under .12.

## Restraint pass (supersedes the lantern glow, beacon, actuator, 5-box prism)

Reference points: Linear, Stripe, Teenage Engineering. Crisp, cool, no glow blobs, no warm tint.

- **Backdrop**: `<Ambient mode="pearl" />` is the default and the one in `App.tsx`. `lantern` stays in `Ambient.tsx` as an option but is not used.
- **Header mark**: a 20x20 inline SVG in `Nav.tsx`: a 1.5px obsidian `#111827` outer ring, a silver `#9aa1ab` inner ring and a square reticle that rotates 0 to 45 degrees with page scroll (`.lens-reticle`, 300ms ease). No gradients, no glow. The old `.beacon` is gone.
- **Decisions core** (`VerificationCore.tsx`, props `step`, `active`, `still`, `onPeek`, `onPick`): an optical signal and threshold analyzer in an octagonal brushed-chrome bezel. A micrometer dial turns per step, five chrome aperture blades withdraw as steps complete, five numbered nodes sit on a track (done: emerald, current: obsidian, ahead: silver), and the lens trace converges from noise to a clean signal inside a dashed emerald threshold band. Everything moves on damped springs. Hover or sweep by angle to peek (`onPeek`), click to hold (`onPick`); `Pipeline.tsx` shows `peek ?? picked ?? reached` and prints that step's gate text under the instrument. It stays `aria-hidden`: the step list is the accessible control.
- **Button language** (end of `styles.css`): `.btn .chip .pill .switch-key .keycap` share one set: `translate: 0 -1px` on hover, border deepening over 220ms `var(--ease)` (`cubic-bezier(0.22,1,0.36,1)`), a soft white specular sweep (`--sweep`), and a press of `translate: 0 .5px; scale: .99` at 90ms. Use the individual `translate`/`scale` properties, never `transform`, so framer-motion transforms are not fought. Nothing bounces. Reduced motion removes all of it. `TapButton` in `Apply.tsx` is now a plain `.btn`.
- **Footer** (`Footer.tsx`): an editorial three-column index under a 1px ink rule. Left: what LanternWatch is, plus `600-REQ REPLAY • DETERMINISTIC LEDGER VERIFIER`. Middle: a numbered section index (`.index-link`, hairline draws left to right on hover, smooth scroll, and the target heading briefly marks itself with `.section-marked`). Right: a `Back to top ↑` text button with a 1px vertical `.top-gauge` driven by scroll, a small magnetic drift for fine pointers, and the stack credits.

## Grid backdrop, frosted glass everywhere, operations pathway (supersedes the pearl default, the octagon dial and the opaque ceramic cards)

- **Backdrop**: `<Ambient mode="grid" />` is the default. A full-resolution fixed canvas (dpr capped at 1.5) draws a perspective grid (floor, and a fainter mirrored ceiling) on plain white. It bends and ripples around the pointer, the horizon and depth lines shift with scroll, white-and-slate refraction lines drift, and the crossings pulse faintly. `pearl` and `lantern` stay as the soft-wash fallbacks (`mode="pearl"` is the one-line rollback). The old dot matrix is gone. Under reduced motion the grid draws once and stops.
- **Frosted glass**: `.surface-ceramic` and `.bento` are now `rgba(255,255,255,.74)` with `blur(18px) saturate(190%)`, a `rgba(255,255,255,.92)` border, a `0 0 0 1px rgba(15,23,42,.06)` outline, soft lift shadow and inset top highlight. On hover they rise 1.5px (`translate`) and the border lights. Console, Postmortem and Limits use it too. Because blur reads whatever is behind, keep cards off busy imagery; the grid is built to refract through them.
- **Cursor sheen**: one global listener (`lib/glass.ts`, `useGlassSheen()` called in `App.tsx`) finds the glass surface under the pointer (`.surface-ceramic, .bento, .glass-live, .well`, and the one around it), and once per frame writes `--mx`, `--my` and `--sheen`. The CSS draws a specular radial highlight and a lit border from them. Do not add per-card pointer listeners; `Bento` only does tilt. Add `.glass-live` to any other element that needs the sheen (it adds `position: relative; isolation: isolate`). `.well` and table or `.hair` rows also light on hover.
- **Operations pathway** (`VerificationCore.tsx`, props `status`, `focus`, `active`, `still`, `onPeek`, `onPick`): five isometric frosted-glass and chrome stations on a zigzag path joined by glass conduits. A light-pulse packet travels them; the conduit behind it is sealed emerald `#10b981`, the running station rises and gets a warm amber ring, finished stations carry a seal. It draws the real pipeline state (`stepStatus` from `lib/pipeline.ts`), nothing of its own. Hover to inspect, click to hold. The frosted `GateCard` under it shows that gate's check and the real recorded figures (`gateRows` in `Pipeline.tsx`). The run records no per-step latency or confidence score, so the card says "not recorded" and never invents one.
- **Auto-start** (`Pipeline.tsx`): an IntersectionObserver (threshold .35) starts the run once the list is on screen, one step every 1.7s, stopping at `decide`. Pressing Next, Start over or any run button takes over for good; "Play through" resets and replays on demand. Reduced motion does not auto-run.
- **Footer**: the three-column index sits in one `surface-glass glass-live` card. Telemetry is two `.spec-pill`s, index links lift 1px on hover with the sliding hairline, and `Back to top ↑` is a `.btn` with the vertical scroll gauge.

## Topographic backdrop, bespoke type, sliding nav capsule, pathway emblems (supersedes the grid default and the three layoutId nav pill)

- **Type**: Space Grotesk (`--font-display`, h1-h3 and `.display-*`), Plus Jakarta Sans (`--font-sans`, body and controls), JetBrains Mono (`--font-mono`, figures, hashes, tokens, telemetry). Loaded from Google Fonts in `index.html`; every stack keeps system fallbacks, so the page is complete offline. The CSP in `vite.config.ts` allows exactly `https://fonts.googleapis.com` (style) and `https://fonts.gstatic.com` (font); `scripts/inline.mjs` leaves those links as links and still rejects any other remote reference. Do not add other origins.
- **Backdrop**: `<Ambient mode="topographic" />` is the default: a 72x42 height field drawn as contour ribbons by marching squares (white line over slate hairline, every 4th level heavier) over soft pearl caustics, at the display rate. The pointer raises a hill under itself so contours gather toward it; scroll drifts the field. Paused while the tab is hidden, drawn once under reduced motion. `grid`, `pearl`, `lantern` remain (`mode="grid"` is the one-line rollback).
- **Hero bay**: the hero's HUD cards and the stage dock are measured (ResizeObserver in `Hero.tsx`) and `IsoStage` takes `inset={{top, bottom}}`, so the 600-bar strip canvas lives only in the bay between them and can never run under either. The long source note moved out of the dock to below the stage. Stage height is `--stage-h` (600-860px, the window under the capsule). A canvas is a replaced element: size it with an explicit `height`, not `top`/`bottom`.
- **Sections**: the `NN / 07` chapter badge is gone (`Section.tsx`). Rhythm tightened: `--sec-pad` and `--band-pad` are 28-44px, `.sec` top padding 20px (a plain section gap is about 78px at 1440).
- **Nav**: one frosted-chrome capsule (`.nav-slide`), positioned by `transform: translate()` and sized by `width`/`height`, all transitioned 560ms `cubic-bezier(0.22,1,0.36,1)`. Its box is measured from the active link (`useLayoutEffect`, ResizeObserver, `document.fonts.ready`). The active section is the last whose top passed 40% of the window, measured on scroll in one rAF; a click holds the capsule for 1.7s so the glide is not fought. Replaced the old IntersectionObserver.
- **Pathway emblems** (`emblems.ts`, called from `VerificationCore.tsx`): detect = glass prism with a scanning beam and a three-ray split; localize = extruded chrome reticle that hunts across the pad and locks on a brick fault node; predict = standing glass panel with two waveforms whose phase gap closes (converging arcs, merges emerald when done); replay = twin meshed brushed-chrome gears; decide = glass-and-chrome hourglass with falling grains that turns over once and seals emerald when the verdict is in. Each emblem has its own clock that advances only while it is awake (the step is running, or it is hovered or held); hover or hold also lights the conduits either side, and a click ripples out of the pad. Emblems are decoration over the real state and carry no figures.
- **Hostile input**: `QuarantineShield` is now a brushed-chrome and glass containment lens with a chrome shackle (withheld) or bracket pair (escaped). `PayloadDiff` follows one token of the real label through three rows (raw, wrapped as data, log line; redaction bars when withheld); hover or press a token (`.tok`).
- **Results**: each outcome in a system summary is a `.metric-key` toggle; the pick highlights matching table cells (`.cell-hl`) and dims the rest (`.cell-dim`), with a count and Clear in the caption.
- **Applying**: each keycard leans toward a mouse pointer (3D tilt written to a wrapper, plus a `.keycard-glint`), and under it a mechanical `.latch` that is the same control as the matching button (operator approves, executor executes, the agent's latch slides, hits the stop and springs back: it is refused). Disabled when it is not that role's turn.

## Pearl restored, larger slabs (supersedes the topographic default)

- **Backdrop**: `<Ambient mode="pearl" />` is the active backdrop and the default again. `topographic`, `grid` and `lantern` remain as modes.
- **Slabs** (`IsoStage.tsx`): heights, extrusion and row spacing are about 22-25% larger (`hUp` .155H, `hFail` .062H, `amp` .145H, `dx`/`dy` x1.22, rows at .42/.615/.81 of the bay), the hover/pin lift is .22 of `hUp`. The canvas lives only in the bay measured between the HUD cards and the dock (`Hero.tsx` re-measures when the 3D layout mounts: the effect depends on `use3d`). Below 1100px the dock's legend is hidden so the bay stays tall enough; `--stage-h` is 640-860px.
