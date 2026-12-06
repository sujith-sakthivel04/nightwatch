import { useEffect, useRef, type ReactNode } from "react";
import { OFFERED, type ArmKey, type CandKey } from "../data";
import { ARM_ORDER, PLANS } from "../lib/tape";
import { useReducedMotion } from "../lib/hooks";
import { TipOverlay, describeRequest, type TipApi } from "./Tapes";

/**
 * The hero stage: 600 monoliths per tape on a plain 2D canvas, drawn in oblique isometric (no 3D library). One monolith is one
 * request. Not replayed yet: a low slab. Answered: a tall white ceramic slab. Failed: a short brick slab. Answered but charged
 * a different amount (once the ledger check is on): a tall chrome slab. Which request failed is illustrative (fixed seed in
 * lib/tape.ts); the counts are the recorded ones. The pointer sends a wave through nearby slabs, hovering names the slab under
 * it and a click pins it. Nothing here changes the replay. Heights are springs held in a Float32Array; React state is never
 * touched from the pointer or the frame loop, and the loop stops when everything is at rest.
 */
export interface StageLive {
  cand: CandKey;
  pos: number;
  showWrong: boolean;
}

const ROW_ARM: ArmKey[] = [...ARM_ORDER]; // back to front: broken release, control, candidate
const N = OFFERED;

export default function IsoStage({ live, children, inset }: { live: StageLive; children?: ReactNode; inset?: { top: number; bottom: number } }) {
  const reduced = useReducedMotion();
  const box = useRef<HTMLDivElement>(null);
  const cv = useRef<HTMLCanvasElement>(null);
  const tip = useRef<TipApi | null>(null);
  const region = useRef<HTMLDivElement>(null);
  const L = useRef(live);
  L.current = live;
  const R = useRef(reduced);
  R.current = reduced;
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    const c = cv.current;
    const g = c?.getContext("2d");
    if (!c || !g) return;
    const hs = new Float32Array(N * 3);
    const ptr = { x: 0, y: 0, on: false };
    let pin = -1; // pinned slab: row * N + i
    let hov = -1;
    let raf = 0;
    let last = 0;
    let W = 0;
    let H = 0;
    let dpr = 1;
    let vis = true;
    let lay = { ox: [0, 0, 0], by: [0, 0, 0], pitch: 1, bw: 1, hUp: 1, hFail: 1, amp: 1, dx: 4, dy: 2.4 };
    let grads: CanvasGradient[] = [];
    let shadow: HTMLCanvasElement | null = null; // a pre-rendered contact shadow, stamped under each slab
    let kb = false; // the pinned slab was chosen with the keyboard
    let pp = L.current.pos; // the replay position as drawn: eased toward the real one so wheel ticks never step

    const fit = () => {
      const r = c.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = r.width;
      H = r.height;
      c.width = Math.round(W * dpr);
      c.height = Math.round(H * dpr);
      const m = W * 0.045;
      const sx = W * 0.022;
      const pitch = (W - 2 * m - 2 * sx) / N;
      lay = {
        ox: [m + 2 * sx, m + sx, m],
        by: [H * 0.42, H * 0.615, H * 0.81],
        pitch,
        bw: Math.max(1, pitch * 0.74),
        hUp: H * 0.155,
        hFail: H * 0.062,
        amp: H * 0.145,
        dx: Math.max(3.6, W * 0.0055),
        dy: Math.max(2.4, W * 0.0034),
      };
      const mk = (top: number, bot: number, stops: [number, string][]) => {
        const gr = g.createLinearGradient(0, top, 0, bot);
        for (const [o, col] of stops) gr.addColorStop(o, col);
        return gr;
      };
      const t = H * 0.155;
      grads = [
        mk(lay.by[2]! - t * 1.3, lay.by[2]!, [[0, "#ffffff"], [1, "#c9cfd8"]]), // ceramic
        mk(lay.by[2]! - t * 1.3, lay.by[2]!, [[0, "#f6f7f9"], [0.35, "#b9bfc8"], [0.55, "#eef0f3"], [1, "#8d949f"]]), // brushed chrome
        mk(lay.by[2]! - t * 0.6, lay.by[2]!, [[0, "#c75a4b"], [1, "#8c2d22"]]), // brick
      ];
      // contact shadow: a soft ellipse on the floor, drawn once and stamped with drawImage (cheaper than 1,800 gradients)
      const sw = Math.ceil((lay.bw * 2 + lay.dx * 2.4) * dpr);
      const sh = Math.ceil(lay.dy * 3.4 * dpr);
      shadow ??= document.createElement("canvas");
      shadow.width = sw;
      shadow.height = sh;
      const sg = shadow.getContext("2d")!;
      sg.scale(sw / 2, sh / 2);
      const rg = sg.createRadialGradient(1, 1, 0, 1, 1, 1);
      rg.addColorStop(0, "rgba(16,22,32,.34)");
      rg.addColorStop(0.55, "rgba(16,22,32,.14)");
      rg.addColorStop(1, "rgba(16,22,32,0)");
      sg.fillStyle = rg;
      sg.fillRect(0, 0, 2, 2);
      draw();
    };

    // One monolith: a lit left/front face, a darker right half of it, the extruded right side face in shade, a specular top cap
    // and a thin bright rim along the top-front bevel.
    const slab = (x: number, yb: number, h: number, f: CanvasGradient | string, cap: string, tone: number) => {
      const { bw, dx, dy } = lay;
      const yt = yb - h;
      g.fillStyle = f;
      g.fillRect(x, yt, bw, h);
      g.fillStyle = `rgba(10,14,20,${0.1 + tone * 0.06})`; // the right half of the front face turns away from the light
      g.fillRect(x + bw * 0.55, yt, bw * 0.45, h);
      g.fillStyle = `rgba(10,14,20,${0.2 + tone * 0.1})`; // the extruded right side face, in shade
      g.beginPath();
      g.moveTo(x + bw, yt);
      g.lineTo(x + bw + dx, yt - dy);
      g.lineTo(x + bw + dx, yb - dy);
      g.lineTo(x + bw, yb);
      g.fill();
      g.fillStyle = cap; // the specular top cap
      g.beginPath();
      g.moveTo(x, yt);
      g.lineTo(x + bw, yt);
      g.lineTo(x + bw + dx, yt - dy);
      g.lineTo(x + dx, yt - dy);
      g.fill();
      if (h > 4) {
        g.fillStyle = "rgba(255,255,255,0.85)"; // rim light on the top-front edge
        g.fillRect(x, yt, bw, Math.max(0.7, bw * 0.28));
      }
    };

    const draw = () => {
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      const s = L.current;
      for (let r = 0; r < 3; r++) {
        const arm = ROW_ARM[r]!;
        const plan = PLANS[s.cand][arm];
        const yb = lay.by[r]!;
        // a soft floor shadow under the whole row, one gradient rather than one per slab
        const sh = g.createLinearGradient(0, yb, 0, yb + H * 0.07);
        sh.addColorStop(0, "rgba(20,26,36,.06)");
        sh.addColorStop(1, "rgba(20,26,36,0)");
        g.fillStyle = sh;
        g.fillRect(lay.ox[r]!, yb, lay.pitch * N + lay.dx, H * 0.07);
        for (let i = 0; i < N; i++) {
          const k = r * N + i;
          const x = lay.ox[r]! + i * lay.pitch;
          const reached = i < pp;
          const failed = reached && plan.fail[i] === 1;
          const wrong = reached && !failed && s.showWrong && plan.wrong[i] === 1;
          const h = hs[k]!;
          const lit = k === pin || k === hov;
          if (reached && shadow) g.drawImage(shadow, x - lay.bw * 0.6, yb - lay.dy * 1.5, shadow.width / dpr, shadow.height / dpr);
          if (failed) slab(x, yb, h, grads[2]!, "#e08a7d", 1);
          else if (wrong) slab(x, yb, h, grads[1]!, "#ffffff", 1);
          else slab(x, yb, h, reached ? grads[0]! : "#e4e6ea", "#ffffff", 0);
          if (lit) {
            g.fillStyle = "#0a0a0a";
            g.fillRect(x - 0.5, yb - h - lay.dy - 5, lay.bw + 1, 2);
          }
        }
        if (pp > 0.5 && pp < N - 0.5) {
          // the playhead: a fine bright line with an ink cap, riding the eased position
          const px = lay.ox[r]! + pp * lay.pitch;
          const ph = g.createLinearGradient(0, yb - lay.hUp * 1.9, 0, yb + lay.dy);
          ph.addColorStop(0, "rgba(10,10,10,0)");
          ph.addColorStop(0.5, "rgba(10,10,10,.5)");
          ph.addColorStop(1, "rgba(10,10,10,.12)");
          g.fillStyle = ph;
          g.fillRect(px - 0.75, yb - lay.hUp * 1.9, 1.5, lay.hUp * 1.9 + lay.dy);
          g.fillStyle = "#0a0a0a";
          g.fillRect(px - 2.5, yb - lay.hUp * 1.9 - 1, 5, 2);
        }
      }
    };

    // One step of the springs. Returns true while anything is still moving.
    const step = (dt: number) => {
      const s = L.current;
      const t = performance.now() / 1000;
      const rate = 1 - Math.exp(-14 * dt);
      let moving = false;
      if (R.current || Math.abs(s.pos - pp) < 0.35) pp = s.pos;
      else {
        pp += (s.pos - pp) * (1 - Math.exp(-10 * dt)); // frame-rate independent exponential damping
        moving = true;
      }
      const sig = W * 0.05;
      const sigY = H * 0.11;
      for (let r = 0; r < 3; r++) {
        const plan = PLANS[s.cand][ROW_ARM[r]!];
        const yb = lay.by[r]!;
        const gy = ptr.on && !R.current ? Math.exp(-(((ptr.y - (yb - lay.hUp * 0.5)) / sigY) ** 2)) : 0;
        for (let i = 0; i < N; i++) {
          const k = r * N + i;
          const reached = i < pp;
          let tg = !reached ? 3 : plan.fail[i] === 1 ? lay.hFail : lay.hUp;
          if (gy > 0.01) {
            const d = (lay.ox[r]! + i * lay.pitch - ptr.x) / sig;
            const gx = Math.exp(-d * d);
            tg += gy * gx * lay.amp * (1 + 0.25 * Math.sin(Math.abs(d) * 4 - t * 7));
          }
          if (k === pin || k === hov) tg += lay.hUp * 0.22;
          const cur = hs[k]!;
          const nx = R.current ? tg : cur + (tg - cur) * rate;
          if (Math.abs(nx - tg) > 0.05) moving = true;
          hs[k] = nx;
        }
      }
      return moving;
    };

    const frame = (ts: number) => {
      raf = 0;
      const dt = last ? Math.min(0.05, (ts - last) / 1000) : 1 / 60;
      last = ts;
      const moving = step(dt) || (ptr.on && !R.current);
      draw();
      if (moving && vis) raf = requestAnimationFrame(frame);
      else last = 0;
    };
    const wake = () => {
      if (!raf && vis) raf = requestAnimationFrame(frame);
    };
    kick.current = wake;

    // Which slab is under the pointer: the nearest tape, then the index along it.
    const pick = () => {
      let best = -1;
      let bd = 1e9;
      for (let r = 0; r < 3; r++) {
        const d = Math.abs(ptr.y - (lay.by[r]! - lay.hUp * 0.5));
        if (d < bd) {
          bd = d;
          best = r;
        }
      }
      const i = Math.round((ptr.x - lay.ox[best]! - lay.bw / 2) / lay.pitch);
      return bd < H * 0.075 && i >= 0 && i < N ? best * N + i : -1;
    };
    const show = (k: number) => {
      if (k < 0) return tip.current?.hide();
      const r = Math.floor(k / N);
      const i = k % N;
      const s = L.current;
      tip.current?.show(
        { arm: ROW_ARM[r]!, i, left: lay.ox[r]! + i * lay.pitch + lay.bw / 2, top: lay.by[r]! - hs[k]! - lay.dy - 6 },
        { cand: s.cand, at: Math.min(N, Math.max(0, Math.round(s.pos))), showWrong: s.showWrong },
      );
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType === "touch" || R.current) return;
      const r = c.getBoundingClientRect();
      ptr.x = e.clientX - r.left;
      ptr.y = e.clientY - r.top;
      ptr.on = true;
      const k = pick();
      if (k !== hov) {
        hov = k;
        show(k >= 0 ? k : pin);
      }
      wake();
    };
    const leave = () => {
      ptr.on = false;
      hov = -1;
      show(pin);
      wake();
    };
    const click = (e: PointerEvent) => {
      const r = c.getBoundingClientRect();
      ptr.x = e.clientX - r.left;
      ptr.y = e.clientY - r.top;
      const k = pick();
      pin = k === pin ? -1 : k;
      kb = false;
      say(-1);
      show(pin >= 0 ? pin : hov);
      wake();
    };

    // Keyboard: the pinned slab is the inspection cursor. Left/Right move it, Shift jumps ten, Up/Down change tape, Home/End go to
    // the ends, Escape clears it. The tooltip shows as for the mouse, and a visually hidden live region says the same in words.
    const say = (k: number) => {
      const el = region.current;
      if (!el) return;
      if (k < 0) {
        el.textContent = "";
        return;
      }
      const r = Math.floor(k / N);
      const s = L.current;
      const d = describeRequest({ arm: ROW_ARM[r]!, i: k % N }, { cand: s.cand, at: Math.min(N, Math.max(0, Math.round(s.pos))), showWrong: s.showWrong });
      el.textContent = `${d.req}, ${d.arm}. ${d.status}.${d.ledger ? ` Ledger: ${d.ledger}.` : ""} ${d.p95}.`;
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        pin = -1;
        kb = false;
        show(hov);
        say(-1);
        wake();
        return;
      }
      const r0 = pin < 0 ? ROW_ARM.length - 1 : Math.floor(pin / N);
      const i0 = pin < 0 ? -1 : pin % N;
      const jump = e.shiftKey ? 10 : 1;
      let r = r0;
      let i = i0;
      if (e.key === "ArrowRight") i = i0 + jump;
      else if (e.key === "ArrowLeft") i = pin < 0 ? 0 : i0 - jump;
      else if (e.key === "ArrowUp") r = Math.max(0, r0 - 1);
      else if (e.key === "ArrowDown") r = Math.min(ROW_ARM.length - 1, r0 + 1);
      else if (e.key === "Home") i = 0;
      else if (e.key === "End") i = N - 1;
      else return;
      e.preventDefault();
      i = Math.min(N - 1, Math.max(0, i));
      pin = r * N + i;
      kb = true;
      show(pin);
      say(pin);
      wake();
    };
    const blur = () => {
      if (!kb) return;
      pin = -1;
      kb = false;
      show(hov);
      say(-1);
      wake();
    };

    const ro = new ResizeObserver(fit);
    ro.observe(c);
    const io = new IntersectionObserver(([e]) => {
      vis = !!e?.isIntersecting;
      if (vis) wake();
    });
    io.observe(c);
    c.addEventListener("pointermove", move, { passive: true });
    c.addEventListener("pointerleave", leave);
    c.addEventListener("pointerdown", click);
    c.addEventListener("keydown", key);
    c.addEventListener("blur", blur);
    fit();
    wake();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      io.disconnect();
      c.removeEventListener("pointermove", move);
      c.removeEventListener("pointerleave", leave);
      c.removeEventListener("pointerdown", click);
      c.removeEventListener("keydown", key);
      c.removeEventListener("blur", blur);
    };
  }, []);

  // Replay position, candidate or ledger switch: let the springs run toward the new heights.
  useEffect(() => kick.current(), [live.cand, live.pos, live.showWrong, reduced]);

  return (
    <div ref={box} className="relative h-full w-full rounded-[28px]">
      <div className="relative h-full w-full overflow-hidden rounded-[28px]">
        <canvas
          ref={cv}
          tabIndex={0}
          role="application"
          aria-roledescription="telemetry stage"
          aria-label="Replay telemetry stage: 600 requests on each of three tapes (broken release, control, candidate). Press the left and right arrow keys to inspect requests, hold Shift to jump by ten, up and down to change tape, Home and End for the ends, Escape to clear."
          style={{ top: inset?.top ?? 0, height: `calc(100% - ${(inset?.top ?? 0) + (inset?.bottom ?? 0)}px)` }}
          className="absolute inset-x-0 w-full touch-pan-y rounded-[28px] outline-none focus-visible:outline-solid focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-focus"
        />
        <div ref={region} className="sr-only" role="status" aria-live="polite" />
        <TipOverlay api={tip} dock />
        <div className="pointer-events-none absolute inset-0 z-10">{children}</div>
      </div>
    </div>
  );
}
