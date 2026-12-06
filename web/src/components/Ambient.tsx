import { useEffect, useRef } from "react";
import { useReducedMotion } from "../lib/hooks";

/**
 * The backdrop. mode "topographic" (the default) is flowing contour ribbons of light over soft pearl caustics that gather toward the
 * pointer; "grid" is a perspective architectural grid on white that bends round the pointer and shifts with
 * scroll; "pearl" and "lantern" are the soft-light washes. The wash modes: a fixed, 192x108 canvas stretched over the viewport (the stretch is the blur). A few pale
 * pearl, silver and ice tints drift slowly and thin silver and white bands ripple across them like light through glass, so the
 * frosted surfaces have something to refract. Decorative and always light. It draws at about 30 fps, costs a few hundred
 * draw calls a second, and under prefers-reduced-motion it draws one still frame and stops.
 */
const W = 192;
const H = 108;
const TINTS: [number, number, number, number, string][] = [
  [0.18, 0.22, 0.55, 0.11, "206,222,246"],
  [0.82, 0.18, 0.5, 0.09, "255,232,218"],
  [0.55, 0.82, 0.6, 0.07, "222,212,248"],
  [0.08, 0.88, 0.45, 0.13, "204,238,234"],
];

/** The mode picks the renderer: "pearl" is the cool pearl-and-silver waves, "lantern" adds warm gold light and split caustics. */
export function Ambient({ mode = "pearl" }: { mode?: "topographic" | "grid" | "pearl" | "lantern" }) {
  const cv = useRef<HTMLCanvasElement>(null);
  const still = useReducedMotion();

  useEffect(() => {
    const c = cv.current;
    const g = c?.getContext("2d");
    if (!c || !g) return;
    let raf = 0;
    let last = 0;
    // pearl: the base renderer, unchanged
    const pearl = (t: number) => {
      g.clearRect(0, 0, W, H);
      TINTS.forEach(([x, y, r, s, rgb], i) => {
        const a = t * s + i * 1.7;
        const cx = (x + Math.sin(a) * 0.18) * W;
        const cy = (y + Math.cos(a * 0.8) * 0.18) * H;
        const gr = g.createRadialGradient(cx, cy, 0, cx, cy, r * W);
        gr.addColorStop(0, `rgba(${rgb},.8)`);
        gr.addColorStop(1, `rgba(${rgb},0)`);
        g.fillStyle = gr;
        g.fillRect(0, 0, W, H);
      });
      g.lineWidth = 5;
      for (let k = 0; k < 5; k++) {
        g.beginPath();
        for (let x = 0; x <= W; x += 6) {
          const y = H * (0.1 + k * 0.2) + Math.sin(x * 0.045 + t * 0.35 + k * 1.3) * H * 0.07 + Math.sin(x * 0.02 - t * 0.2 + k) * H * 0.05;
          if (x) g.lineTo(x, y);
          else g.moveTo(x, y);
        }
        g.strokeStyle = k % 2 ? "rgba(255,255,255,.75)" : "rgba(150,166,190,.13)";
        g.stroke();
      }
    };
    // lantern: pearl, plus two drifting pools of warm gold light and prismatic caustic ribbons (a gold, a pink and a cyan line
    // a pixel apart, the way light splits in glass). Everything stays very light.
    const lantern = (t: number) => {
      pearl(t);
      ([[0.3, 0.55, 0.05], [0.74, 0.4, 0.08]] as const).forEach(([x, y, s], i) => {
        const a = t * s + i * 2.4;
        const cx = (x + Math.sin(a) * 0.14) * W;
        const cy = (y + Math.cos(a * 1.2) * 0.16) * H;
        const gr = g.createRadialGradient(cx, cy, 0, cx, cy, W * 0.34);
        gr.addColorStop(0, "rgba(255,214,130,.26)");
        gr.addColorStop(1, "rgba(255,214,130,0)");
        g.fillStyle = gr;
        g.fillRect(0, 0, W, H);
      });
      g.lineWidth = 1.8;
      const split: [string, number][] = [["rgba(255,196,90,.11)", -1.6], ["rgba(255,150,190,.07)", 0], ["rgba(110,200,255,.08)", 1.6]];
      for (let k = 0; k < 3; k++) {
        for (const [col, dy] of split) {
          g.beginPath();
          for (let x = 0; x <= W; x += 6) {
            const y = H * (0.22 + k * 0.28) + dy + Math.sin(x * 0.03 - t * 0.28 + k * 2.1) * H * 0.09 + Math.sin(x * 0.07 + t * 0.17) * H * 0.025;
            if (x) g.lineTo(x, y);
            else g.moveTo(x, y);
          }
          g.strokeStyle = col;
          g.stroke();
        }
      }
    };
    // grid: a precision perspective grid on plain white. It bends and ripples around the pointer, the horizon and the depth lines
    // shift with scroll, optical refraction lines drift across it, and the crossings pulse faintly like a calibration bench.
    let vw = 0;
    let vh = 0;
    let dpr = 1;
    const ptr = { x: 0, y: 0, on: false, s: 0 };
    const fitGrid = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      vw = window.innerWidth;
      vh = window.innerHeight;
      c.width = Math.round(vw * dpr);
      c.height = Math.round(vh * dpr);
    };
    // topographic: a slowly drifting height field, drawn as contour ribbons by marching squares (each ribbon a white line over a slate hairline).
    // The pointer raises a soft hill under itself so the contours gather toward it; a few pale pearl caustics drift behind.
    const CX = 72;
    const CY = 42;
    const fld = new Float32Array((CX + 1) * (CY + 1));
    const topo = (t: number) => {
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, vw, vh);
      ptr.s += ((ptr.on ? 1 : 0) - ptr.s) * 0.07;
      const sy = window.scrollY * 0.0006;
      const px = ptr.x / vw;
      const py = ptr.y / vh;
      const asp = vw / vh;
      for (let j = 0; j <= CY; j++) {
        for (let i = 0; i <= CX; i++) {
          const x = i / CX;
          const y = j / CY + sy;
          let v = 0.5 + 0.22 * Math.sin(x * 4.1 + Math.sin(y * 3.2 + t * 0.1) * 1.5 + t * 0.07) + 0.17 * Math.sin(y * 5.3 - x * 2.2 - t * 0.09) + 0.09 * Math.sin((x + y) * 9 + t * 0.12);
          const dx = (x - px) * asp;
          const dy = j / CY - py;
          v += 0.34 * ptr.s * Math.exp(-(dx * dx + dy * dy) / 0.045);
          fld[j * (CX + 1) + i] = v;
        }
      }
      const gl: [number, number, number][] = [[0.2, 0.3, 0.5], [0.8, 0.7, 0.42], [0.55, 0.15, 0.36]];
      for (const [x, y, r] of gl) {
        const a = t * 0.05 + x * 9;
        const gr = g.createRadialGradient(vw * (x + Math.sin(a) * 0.08), vh * (y + Math.cos(a) * 0.08), 0, vw * (x + Math.sin(a) * 0.08), vh * (y + Math.cos(a) * 0.08), vw * r);
        gr.addColorStop(0, "rgba(196,208,226,.2)");
        gr.addColorStop(1, "rgba(196,208,226,0)");
        g.fillStyle = gr;
        g.fillRect(0, 0, vw, vh);
      }
      const cw = vw / CX;
      const ch = vh / CY;
      const minor = new Path2D();
      const major = new Path2D();
      const LV = 15;
      for (let l = 1; l < LV; l++) {
        const L = l / LV;
        const path = l % 4 === 0 ? major : minor;
        for (let j = 0; j < CY; j++) {
          for (let i = 0; i < CX; i++) {
            const k = j * (CX + 1) + i;
            const a = fld[k]!; // top-left
            const b = fld[k + 1]!; // top-right
            const c = fld[k + CX + 2]!; // bottom-right
            const d = fld[k + CX + 1]!; // bottom-left
            const m = (a < L ? 1 : 0) | (b < L ? 2 : 0) | (c < L ? 4 : 0) | (d < L ? 8 : 0);
            if (m === 0 || m === 15) continue;
            const x0 = i * cw;
            const y0 = j * ch;
            const T: [number, number] = [x0 + (cw * (L - a)) / (b - a), y0];
            const Rt: [number, number] = [x0 + cw, y0 + (ch * (L - b)) / (c - b)];
            const B: [number, number] = [x0 + (cw * (L - d)) / (c - d), y0 + ch];
            const Lf: [number, number] = [x0, y0 + (ch * (L - a)) / (d - a)];
            const seg = (p: [number, number], q: [number, number]) => {
              path.moveTo(p[0], p[1]);
              path.lineTo(q[0], q[1]);
            };
            if (m === 1 || m === 14) seg(T, Lf);
            else if (m === 2 || m === 13) seg(T, Rt);
            else if (m === 4 || m === 11) seg(Rt, B);
            else if (m === 8 || m === 7) seg(B, Lf);
            else if (m === 3 || m === 12) seg(Rt, Lf);
            else if (m === 6 || m === 9) seg(T, B);
            else {
              seg(T, Lf);
              seg(Rt, B);
            }
          }
        }
      }
      g.lineJoin = "round";
      g.lineCap = "round";
      g.lineWidth = 4;
      g.strokeStyle = "rgba(255,255,255,.85)";
      g.stroke(minor);
      g.stroke(major);
      g.lineWidth = 1;
      g.strokeStyle = "rgba(100,116,139,.15)";
      g.stroke(minor);
      g.strokeStyle = "rgba(71,85,105,.3)";
      g.stroke(major);
    };
    const drawGrid = (t: number) => {
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, vw, vh);
      const doc = Math.max(1, document.documentElement.scrollHeight - vh);
      const sp = Math.min(1, window.scrollY / doc);
      ptr.s += ((ptr.on ? 1 : 0) - ptr.s) * 0.06;
      const hy = vh * (0.4 - 0.1 * sp);
      const vx = vw / 2 + (ptr.x - vw / 2) * 0.03 * ptr.s;
      const by = vh * 1.06;
      const depth = by - hy;
      const phase = (window.scrollY * 0.0007 + t * 0.015) % 1;
      // the pointer bends whatever passes near it, and sends a slow ripple outward
      const warp = (x: number, y: number): [number, number] => {
        if (ptr.s < 0.01) return [x, y];
        const dx = x - ptr.x;
        const dy = y - ptr.y;
        const r2 = dx * dx + dy * dy;
        if (r2 > 90000) return [x, y];
        const r = Math.sqrt(r2) + 0.001;
        const f = Math.exp(-r2 / 14000) * ptr.s;
        const k = (16 * f + 4 * Math.sin(r * 0.06 - t * 3) * f) / r;
        return [x + dx * k, y + dy * k];
      };
      const SLATE = "100,116,139";
      const minor = new Path2D();
      const major = new Path2D();
      const line = (path: Path2D, pts: [number, number][]) => {
        pts.forEach(([x, y], i) => (i ? path.lineTo(x, y) : path.moveTo(x, y)));
      };
      const nodes: [number, number, number, number][] = [];
      const R = 14; // radial lines each side of centre
      const J = 15; // depth lines
      for (let half = 0; half < 2; half++) {
        const side = half === 0 ? 1 : -1; // 1: floor, -1: ceiling (a mirror about the horizon, fainter)
        const alpha = half === 0 ? 1 : 0.55;
        for (let k = -R; k <= R; k++) {
          const bx = vx + k * (vw / 9);
          const pts: [number, number][] = [];
          for (let i = 0; i <= 14; i++) {
            const y = hy + (depth * i) / 14;
            const x = vx + ((bx - vx) * (y - hy)) / depth;
            pts.push(warp(x, hy + side * (y - hy) * (half === 0 ? 1 : 0.8)));
          }
          line(k % 4 === 0 ? major : minor, pts);
          void alpha;
        }
        for (let j = 0; j < J; j++) {
          const d = Math.pow((j + phase) / J, 1.9);
          const y = hy + side * depth * d * (half === 0 ? 1 : 0.8);
          if (d < 0.004) continue;
          const pts: [number, number][] = [];
          for (let x = -30; x <= vw + 30; x += 30) pts.push(warp(x, y));
          line(j % 4 === 0 ? major : minor, pts);
          if (half === 0 && j % 2 === 0) {
            for (let k = -R; k <= R; k += 2) {
              const bx = vx + k * (vw / 9);
              const x = vx + (bx - vx) * d;
              const [wx, wy] = warp(x, y);
              nodes.push([wx, wy, d, (k * 7 + j * 3) * 0.7]);
            }
          }
        }
      }
      g.lineWidth = 1;
      g.strokeStyle = `rgba(${SLATE},.14)`;
      g.stroke(minor);
      g.strokeStyle = `rgba(${SLATE},.26)`;
      g.stroke(major);
      // optical refraction lines: a white line and a slate hairline a pixel apart, drifting
      for (let i = 0; i < 3; i++) {
        const pts: [number, number][] = [];
        for (let x = -20; x <= vw + 20; x += 24) {
          const y = vh * (0.18 + i * 0.3) + Math.sin(x * 0.004 + t * 0.2 + i * 2) * vh * 0.045 + sp * vh * 0.04 * (i - 1);
          pts.push(warp(x, y));
        }
        const p = new Path2D();
        line(p, pts);
        g.strokeStyle = "rgba(255,255,255,.9)";
        g.lineWidth = 2.5;
        g.stroke(p);
        g.strokeStyle = `rgba(${SLATE},.12)`;
        g.lineWidth = 1;
        g.translate(0, 1.5);
        g.stroke(p);
        g.translate(0, -1.5);
      }
      // fade the lines out into the horizon so the room has no hard seam
      g.globalCompositeOperation = "destination-out";
      const fade = g.createLinearGradient(0, hy - vh * 0.13, 0, hy + vh * 0.2);
      fade.addColorStop(0, "rgba(0,0,0,0)");
      fade.addColorStop(0.5, "rgba(0,0,0,.92)");
      fade.addColorStop(1, "rgba(0,0,0,0)");
      g.fillStyle = fade;
      g.fillRect(0, hy - vh * 0.13, vw, vh * 0.33);
      g.globalCompositeOperation = "source-over";
      // the pulsing intersection nodes
      for (const [x, y, d, ph] of nodes) {
        if (y > vh + 4 || x < -4 || x > vw + 4) continue;
        const a = 0.18 + 0.2 * (0.5 + 0.5 * Math.sin(t * 1.3 + ph)) * Math.min(1, d * 3);
        g.fillStyle = `rgba(71,85,105,${a.toFixed(3)})`;
        g.beginPath();
        g.arc(x, y, 1 + d * 1.6, 0, Math.PI * 2);
        g.fill();
      }
    };
    const full = mode === "grid" || mode === "topographic";
    const draw = mode === "topographic" ? topo : mode === "grid" ? drawGrid : mode === "pearl" ? pearl : lantern;
    const loop = (ts: number) => {
      raf = requestAnimationFrame(loop);
      if (!full && ts - last < 33) return; // the washes run at about 30 fps; the grid and the contours at the display rate
      last = ts;
      draw(ts / 1000);
    };
    let onVis = () => {};
    if (full) {
      fitGrid();
      const onMove = (e: PointerEvent) => {
        ptr.x = e.clientX;
        ptr.y = e.clientY;
        ptr.on = true;
      };
      const onLeave = () => {
        ptr.on = false;
      };
      const onSize = () => {
        fitGrid();
        if (still) draw(3);
      };
      window.addEventListener("resize", onSize);
      if (still) draw(3);
      else {
        window.addEventListener("pointermove", onMove, { passive: true });
        document.documentElement.addEventListener("pointerleave", onLeave);
        // paused while the tab is hidden
        onVis = () => {
          cancelAnimationFrame(raf);
          if (!document.hidden) raf = requestAnimationFrame(loop);
        };
        document.addEventListener("visibilitychange", onVis);
        raf = requestAnimationFrame(loop);
      }
      return () => {
        cancelAnimationFrame(raf);
        document.removeEventListener("visibilitychange", onVis);
        window.removeEventListener("resize", onSize);
        window.removeEventListener("pointermove", onMove);
        document.documentElement.removeEventListener("pointerleave", onLeave);
      };
    }
    if (still) draw(3);
    else raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [still, mode]);

  return <canvas key={mode} ref={cv} width={W} height={H} aria-hidden="true" className="pointer-events-none fixed inset-0 -z-10 h-full w-full" />;
}
