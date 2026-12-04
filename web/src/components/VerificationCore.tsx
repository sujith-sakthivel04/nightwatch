import { useEffect, useRef } from "react";
import type { MotionValue } from "motion/react";

/**
 * A small piece of decoration for the "Decisions" section, drawn on a 2D canvas (no 3D library): a ceramic core wrapped in chrome
 * and wireframe layers. Scrolling through the five steps turns it, and each step adds one layer (detect: the core; localize: an
 * inner frame; predict: a ring; replay: three orbiting probes, one per tape; decide: the closed outer frame). It shows where you
 * are on the page, carries no data and is hidden from assistive technology.
 */
const LAYERS = 5;

type V = [number, number, number];
const PHI = (1 + Math.sqrt(5)) / 2;
const ICO: V[] = [];
for (const a of [-1, 1]) for (const b of [-PHI, PHI]) ICO.push([0, a, b], [a, b, 0], [b, 0, a]);
const OCT: V[] = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];
const edges = (vs: V[]): [number, number][] => {
  const d = (a: V, b: V) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
  let min = Infinity;
  for (let i = 0; i < vs.length; i++) for (let j = i + 1; j < vs.length; j++) min = Math.min(min, d(vs[i]!, vs[j]!));
  const out: [number, number][] = [];
  for (let i = 0; i < vs.length; i++) for (let j = i + 1; j < vs.length; j++) if (d(vs[i]!, vs[j]!) < min * 1.01) out.push([i, j]);
  return out;
};
const ICO_E = edges(ICO);
const OCT_E = edges(OCT);

export function VerificationCore({ progress, active, still }: { progress: MotionValue<number>; active: boolean; still: boolean }) {
  const cv = useRef<HTMLCanvasElement>(null);
  const live = useRef({ active, still });
  live.current = { active, still };
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    const c = cv.current;
    const g = c?.getContext("2d");
    if (!c || !g) return;
    const lv = new Array<number>(LAYERS).fill(0);
    let raf = 0;
    let last = 0;
    let S = 0;
    let dpr = 1;

    const fit = () => {
      const r = c.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      S = r.width;
      c.width = c.height = Math.round(S * dpr);
    };

    const frame = (ts: number) => {
      raf = 0;
      const { active: on, still: calm } = live.current;
      if (!on) {
        last = 0;
        return;
      }
      const dt = last ? Math.min(0.05, (ts - last) / 1000) : 1 / 60;
      last = ts;
      const t = ts / 1000;
      const p = Math.min(1, Math.max(0, progress.get()));
      const stp = Math.min(LAYERS - 1, Math.floor(p * LAYERS));
      let moving = !calm;
      for (let j = 1; j < LAYERS; j++) {
        const tg = stp >= j ? 1 : 0;
        lv[j] = lv[j]! + (tg - lv[j]!) * (1 - Math.exp(-6 * dt));
        if (Math.abs(lv[j]! - tg) > 0.003) moving = true;
      }
      const yaw = calm ? 0.7 : p * Math.PI * 3 + t * 0.12;
      const pit = calm ? 0.35 : 0.3 + Math.sin(p * Math.PI * 2) * 0.28;
      const R = S * 0.3 * (0.92 + stp * 0.03);
      const cx = S / 2;
      const cy = S / 2;
      const cyw = Math.cos(yaw);
      const syw = Math.sin(yaw);
      const cp = Math.cos(pit);
      const sp = Math.sin(pit);
      const proj = (v: V, k: number): [number, number] => {
        const x = v[0] * k;
        const y = v[1] * k;
        const z = v[2] * k;
        const x1 = x * cyw + z * syw;
        const z1 = -x * syw + z * cyw;
        const y1 = y * cp - z1 * sp;
        const z2 = y * sp + z1 * cp;
        const f = 1 / (1 - z2 / (S * 2.2));
        return [cx + x1 * f, cy + y1 * f];
      };

      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, S, S);
      const sh = g.createRadialGradient(cx, cy + R * 1.55, 0, cx, cy + R * 1.55, R * 1.1);
      sh.addColorStop(0, "rgba(20,26,36,.16)");
      sh.addColorStop(1, "rgba(20,26,36,0)");
      g.fillStyle = sh;
      g.fillRect(0, cy + R * 0.9, S, R * 1.3);
      const pulse = stp === 4 ? 1.05 + Math.sin(t * 2.2) * 0.015 : 1;
      const core = g.createRadialGradient(cx - R * 0.26, cy - R * 0.3, R * 0.05, cx, cy, R * 0.5 * pulse);
      core.addColorStop(0, "#ffffff");
      core.addColorStop(0.7, "#eceef2");
      core.addColorStop(1, "#cfd3da");
      g.fillStyle = core;
      g.beginPath();
      g.arc(cx, cy, R * 0.5 * pulse, 0, Math.PI * 2);
      g.fill();
      // the right side turns away from the light, and a bright rim catches the top left
      const side = g.createLinearGradient(cx - R * 0.5, cy, cx + R * 0.5, cy);
      side.addColorStop(0.55, "rgba(10,14,20,0)");
      side.addColorStop(1, "rgba(10,14,20,.16)");
      g.fillStyle = side;
      g.beginPath();
      g.arc(cx, cy, R * 0.5 * pulse, 0, Math.PI * 2);
      g.fill();
      g.strokeStyle = "rgba(255,255,255,.85)";
      g.lineWidth = 1.5;
      g.beginPath();
      g.arc(cx, cy, R * 0.5 * pulse - 1, Math.PI * 0.95, Math.PI * 1.6);
      g.stroke();

      const wire = (vs: V[], es: [number, number][], k: number, a: number, col: string) => {
        if (a < 0.01) return;
        const pts = vs.map((v) => proj(v, k));
        g.strokeStyle = col;
        g.globalAlpha = a;
        g.lineWidth = 1;
        g.beginPath();
        for (const [i, j] of es) {
          g.moveTo(pts[i]![0], pts[i]![1]);
          g.lineTo(pts[j]![0], pts[j]![1]);
        }
        g.stroke();
        g.globalAlpha = 1;
      };
      wire(OCT, OCT_E, R * 0.72 * (0.6 + 0.4 * lv[1]!), lv[1]! * 0.6, "#5b6268");
      if (lv[2]! > 0.01) {
        const ring = g.createLinearGradient(cx - R, cy, cx + R, cy);
        ring.addColorStop(0, "#9aa1ab");
        ring.addColorStop(0.5, "#f6f7f9");
        ring.addColorStop(1, "#8a919c");
        g.globalAlpha = lv[2]!;
        const trace = (dy: number) => {
          g.beginPath();
          for (let a = 0; a <= 64; a++) {
            const th = (a / 64) * Math.PI * 2;
            const q = proj([Math.cos(th), 0, Math.sin(th)], R * 0.85 * (0.6 + 0.4 * lv[2]!));
            if (a) g.lineTo(q[0], q[1] + dy);
            else g.moveTo(q[0], q[1] + dy);
          }
          g.stroke();
        };
        g.strokeStyle = "rgba(20,26,36,.18)"; // the ring's shadow, offset below it
        g.lineWidth = 3;
        trace(3);
        g.strokeStyle = ring;
        g.lineWidth = 3;
        trace(0);
        g.strokeStyle = "rgba(255,255,255,.85)"; // rim light along the ring
        g.lineWidth = 0.8;
        trace(-1);
        g.globalAlpha = 1;
      }
      if (lv[3]! > 0.01) {
        for (let k = 0; k < 3; k++) {
          const th = (k * Math.PI * 2) / 3 + (calm ? 0 : t * 0.8 + p * 4);
          const q = proj([Math.cos(th), 0.12 * (k - 1), Math.sin(th)], R * 0.95 * (0.6 + 0.4 * lv[3]!));
          const pr = g.createRadialGradient(q[0] - 2, q[1] - 2, 0.5, q[0], q[1], 7);
          pr.addColorStop(0, "#ffffff");
          pr.addColorStop(0.5, "#c9cdd4");
          pr.addColorStop(1, "#7f8691");
          g.globalAlpha = lv[3]!;
          g.fillStyle = pr;
          g.beginPath();
          g.arc(q[0], q[1], 6, 0, Math.PI * 2);
          g.fill();
          g.globalAlpha = 1;
        }
      }
      wire(ICO, ICO_E, R * 0.66 * (0.6 + 0.4 * lv[4]!), lv[4]! * 0.9, "#0a0a0a");
      if (moving) raf = requestAnimationFrame(frame);
      else last = 0;
    };
    const wake = () => {
      if (!raf) raf = requestAnimationFrame(frame);
    };
    kick.current = wake;
    const ro = new ResizeObserver(() => {
      fit();
      wake();
    });
    ro.observe(c);
    const un = progress.on("change", wake);
    fit();
    wake();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      un();
    };
  }, [progress]);

  useEffect(() => kick.current(), [active, still]);

  return <canvas ref={cv} aria-hidden="true" className="block aspect-square w-full" />;
}
