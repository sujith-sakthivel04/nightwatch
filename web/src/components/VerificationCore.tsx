import { useEffect, useRef } from "react";
import { drawEmblem } from "./emblems";

/**
 * The operations pathway for the "Decisions" section, drawn on a 2D canvas (no 3D library) in oblique isometric. Five frosted-glass
 * and brushed-chrome stations stand along a zigzag path: detect, localize, predict, replay, decide. A light-pulse packet travels
 * the conduits as the run advances; the conduit behind it is sealed in emerald, the station the run is on gets a warm optical
 * ring and rises a little, and finished stations carry an emerald seal. Each station carries its own animated emblem (see emblems.ts):
 * hovering or holding a station wakes its emblem and lights the conduits either side of it. Hover a station to inspect it, click to hold it.
 * It draws the run's real state (the `status` of each step, from the pipeline state machine) and nothing more: it carries no
 * figures of its own, and the step list beside it is the accessible way to do the same things.
 */
export type StepStatus = "todo" | "now" | "done";
const NAMES = ["DETECT", "LOCALIZE", "PREDICT", "REPLAY", "DECIDE"];
const N = NAMES.length;
const TAU = Math.PI * 2;
const GREEN = "#10b981";
const AMBER = "#f5a524";

interface Props {
  status: StepStatus[];
  /** the station being inspected (hovered or held), or null */
  focus: number | null;
  active: boolean;
  still: boolean;
  onPeek?: (i: number | null) => void;
  onPick?: (i: number) => void;
}

export function VerificationCore({ status, focus, active, still, onPeek, onPick }: Props) {
  const cv = useRef<HTMLCanvasElement>(null);
  const live = useRef({ status, focus, active, still });
  live.current = { status, focus, active, still };
  const cb = useRef({ onPeek, onPick });
  cb.current = { onPeek, onPick };
  const kick = useRef<() => void>(() => {});

  useEffect(() => {
    const c = cv.current;
    const g = c?.getContext("2d");
    if (!c || !g) return;
    const lift = new Float32Array(N);
    const ph = new Float32Array(N); // each emblem's own clock: it advances only while the emblem is awake
    const aw = new Float32Array(N); // how awake it is, 0..1
    const ripple = new Float32Array(N); // a click ripple, 1 -> 0
    let flip = 0; // the hourglass turning over once the verdict is in, 0..1
    let P = 0; // where the packet is on the path, in stations (0..4)
    let raf = 0;
    let last = 0;
    let W = 0;
    let H = 0;
    let dpr = 1;
    let hov = -1;
    let C: [number, number][] = [];
    let tw = 0; // half width of a platform's top
    const th = () => tw / 2;
    const depth = () => Math.max(9, tw * 0.17);

    const fit = () => {
      const r = c.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = r.width;
      H = r.height;
      c.width = Math.round(W * dpr);
      c.height = Math.round(H * dpr);
      tw = W * 0.15;
      const cw = W * 0.2;
      const y0 = H * 0.15;
      C = [];
      for (let i = 0; i < N; i++) {
        const g0 = i % 2 === 0 ? 0 : 2; // zigzag between two iso columns
        C.push([W / 2 + (g0 - 1) * cw, y0 + i * (cw * 1.0)]);
      }
    };

    const at = (p: number): [number, number] => {
      const k = Math.min(N - 2, Math.max(0, Math.floor(p)));
      const f = Math.min(1, Math.max(0, p - k));
      return [C[k]![0] + (C[k + 1]![0] - C[k]![0]) * f, C[k]![1] + (C[k + 1]![1] - C[k]![1]) * f];
    };

    const platform = (i: number, st: StepStatus, lf: number, focused: boolean, t: number, calm: boolean) => {
      const [x, y] = C[i]!;
      const yb = y - lf;
      const d = depth();
      const h = th();
      // floor shadow, which spreads as the platform rises
      g.fillStyle = `rgba(20,26,36,${0.16 - lf * 0.004})`;
      g.beginPath();
      g.ellipse(x, y + d + 3, tw * (1 + lf * 0.01), h * 1.05, 0, 0, TAU);
      g.fill();
      // side faces: brushed chrome, darker to the right
      const lg = g.createLinearGradient(x - tw, 0, x, 0);
      lg.addColorStop(0, "#e4e7ec");
      lg.addColorStop(1, "#b4bac4");
      g.fillStyle = lg;
      g.beginPath();
      g.moveTo(x - tw, yb);
      g.lineTo(x, yb + h);
      g.lineTo(x, yb + h + d);
      g.lineTo(x - tw, yb + d);
      g.closePath();
      g.fill();
      const rg = g.createLinearGradient(x, 0, x + tw, 0);
      rg.addColorStop(0, "#9aa1ab");
      rg.addColorStop(1, "#7a818c");
      g.fillStyle = rg;
      g.beginPath();
      g.moveTo(x, yb + h);
      g.lineTo(x + tw, yb);
      g.lineTo(x + tw, yb + d);
      g.lineTo(x, yb + h + d);
      g.closePath();
      g.fill();
      // the glass top
      const top = () => {
        g.beginPath();
        g.moveTo(x, yb - h);
        g.lineTo(x + tw, yb);
        g.lineTo(x, yb + h);
        g.lineTo(x - tw, yb);
        g.closePath();
      };
      top();
      const tg = g.createLinearGradient(x - tw, yb - h, x + tw, yb + h);
      tg.addColorStop(0, "rgba(255,255,255,.98)");
      tg.addColorStop(1, "rgba(232,236,241,.94)");
      g.fillStyle = tg;
      g.fill();
      g.strokeStyle = focused ? "#111827" : "rgba(90,98,110,.7)";
      g.lineWidth = focused ? 1.6 : 0.8;
      g.stroke();
      g.strokeStyle = "rgba(255,255,255,.95)"; // specular rim along the two back edges
      g.lineWidth = 1.25;
      g.beginPath();
      g.moveTo(x - tw + 1, yb);
      g.lineTo(x, yb - h + 1);
      g.lineTo(x + tw - 1, yb);
      g.stroke();
      // the inset: a recessed pad that carries the state
      g.beginPath();
      g.ellipse(x, yb, tw * 0.58, h * 0.58, 0, 0, TAU);
      const pad = g.createLinearGradient(x, yb - h * 0.6, x, yb + h * 0.6);
      pad.addColorStop(0, "rgba(10,14,20,.08)");
      pad.addColorStop(1, "rgba(255,255,255,.9)");
      g.fillStyle = pad;
      g.fill();
      if (st === "now") {
        const pulse = calm ? 0.5 : 0.5 + Math.sin(t * 3) * 0.5;
        g.strokeStyle = `rgba(245,165,36,${0.18 + pulse * 0.2})`;
        g.lineWidth = 6;
        g.beginPath();
        g.ellipse(x, yb, tw * (0.66 + pulse * 0.04), h * (0.66 + pulse * 0.04), 0, 0, TAU);
        g.stroke();
        g.strokeStyle = AMBER;
        g.lineWidth = 2.25;
        g.beginPath();
        g.ellipse(x, yb, tw * 0.58, h * 0.58, 0, 0, TAU);
        g.stroke();
      } else if (st === "done") {
        g.strokeStyle = GREEN;
        g.lineWidth = 2.25;
        g.beginPath();
        g.ellipse(x, yb, tw * 0.58, h * 0.58, 0, 0, TAU);
        g.stroke();
      } else {
        g.strokeStyle = "rgba(141,148,159,.7)";
        g.lineWidth = 1;
        g.setLineDash([3, 3]);
        g.beginPath();
        g.ellipse(x, yb, tw * 0.58, h * 0.58, 0, 0, TAU);
        g.stroke();
        g.setLineDash([]);
      }
      // a click ripples out of the pad
      if (ripple[i]! > 0.01) {
        const q = 1 - ripple[i]!;
        g.strokeStyle = `rgba(17,24,39,${(0.35 * ripple[i]!).toFixed(3)})`;
        g.lineWidth = 1.5;
        g.beginPath();
        g.ellipse(x, yb, tw * (0.58 + q * 0.45), h * (0.58 + q * 0.45), 0, 0, TAU);
        g.stroke();
      }
      // the emblem stands on the pad
      g.save();
      g.translate(x, yb);
      g.scale((tw / 60) * 1.15, (tw / 60) * 1.15);
      drawEmblem(g, i, st, ph[i]!, aw[i]!, i === N - 1 ? flip : 0);
      g.restore();
      // a sealed step carries an emerald check badge on the pad's far corner
      g.textAlign = "center";
      g.textBaseline = "middle";
      if (st === "done") {
        const bx = x + tw * 0.56;
        const by = yb - h * 0.5;
        g.fillStyle = GREEN;
        g.beginPath();
        g.arc(bx, by, 7.5, 0, TAU);
        g.fill();
        g.strokeStyle = "#ffffff";
        g.lineWidth = 1.8;
        g.lineCap = "round";
        g.lineJoin = "round";
        g.beginPath();
        g.moveTo(bx - 3.2, by + 0.2);
        g.lineTo(bx - 0.8, by + 2.6);
        g.lineTo(bx + 3.4, by - 2.4);
        g.stroke();
      }
      g.font = `600 ${Math.max(9, W * 0.026)}px "JetBrains Mono", ui-monospace, Consolas, monospace`;
      g.fillStyle = st === "done" ? "#0b7d57" : st === "now" ? "#111827" : "#8d949f";
      g.fillText(`${i + 1} · ${NAMES[i]!}`, x, y + h + d + Math.max(11, W * 0.032));
    };

    const frame = (ts: number) => {
      raf = 0;
      const { status: ss, focus: fo, active: on, still: calm } = live.current;
      if (!on) {
        last = 0;
        return;
      }
      const dt = last ? Math.min(0.05, (ts - last) / 1000) : 1 / 60;
      last = ts;
      const t = calm ? 0 : ts / 1000;
      const now = ss.findIndex((s) => s === "now");
      const allDone = ss.every((s) => s === "done");
      const tgP = now >= 0 ? now : allDone ? N - 1 : 0;
      if (calm || tgP < P) P = tgP; // a rewind (a new round) is not animated backwards
      else P += (tgP - P) * (1 - Math.exp(-2.4 * dt));
      let settled = Math.abs(tgP - P) < 0.004;
      for (let i = 0; i < N; i++) {
        const awake = ss[i] === "now" || i === hov || i === fo ? 1 : 0;
        aw[i] = calm ? 0 : aw[i]! + (awake - aw[i]!) * (1 - Math.exp(-6 * dt));
        ph[i] = ph[i]! + (calm ? 0 : dt * aw[i]!);
        ripple[i] = Math.max(0, ripple[i]! - dt * 1.6);
        const tg = (ss[i] === "now" ? 8 : 0) + (i === hov || i === fo ? 5 : 0);
        lift[i] = calm ? tg : lift[i]! + (tg - lift[i]!) * (1 - Math.exp(-10 * dt));
        if (Math.abs(tg - lift[i]!) > 0.05) settled = false;
      }

      flip = ss[N - 1] === "done" ? (calm ? 1 : Math.min(1, flip + dt / 1.1)) : 0;
      const hl = hov >= 0 ? hov : fo ?? -1; // the station being inspected lights the conduits either side of it
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);

      // conduits: a glass tube, the emerald seal up to the packet, and a dashed flow ahead of it
      g.lineCap = "round";
      for (let k = 0; k < N - 1; k++) {
        const a = C[k]!;
        const b = C[k + 1]!;
        if (hl >= 0 && (k === hl || k === hl - 1)) {
          g.strokeStyle = "rgba(245,165,36,.28)";
          g.lineWidth = 17;
          g.beginPath();
          g.moveTo(a[0], a[1]);
          g.lineTo(b[0], b[1]);
          g.stroke();
        }
        g.strokeStyle = "rgba(20,26,36,.1)";
        g.lineWidth = 9;
        g.beginPath();
        g.moveTo(a[0], a[1] + 7);
        g.lineTo(b[0], b[1] + 7);
        g.stroke();
        g.strokeStyle = "rgba(196,202,212,.7)";
        g.lineWidth = 9;
        g.beginPath();
        g.moveTo(a[0], a[1]);
        g.lineTo(b[0], b[1]);
        g.stroke();
        g.strokeStyle = "rgba(255,255,255,.9)";
        g.lineWidth = 2.5;
        g.beginPath();
        g.moveTo(a[0], a[1] - 1.5);
        g.lineTo(b[0], b[1] - 1.5);
        g.stroke();
        const f = Math.min(1, Math.max(0, P - k));
        if (f > 0.002) {
          const e = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
          g.strokeStyle = GREEN;
          g.lineWidth = 4.5;
          g.beginPath();
          g.moveTo(a[0], a[1]);
          g.lineTo(e[0]!, e[1]!);
          g.stroke();
          g.strokeStyle = "rgba(255,255,255,.7)";
          g.lineWidth = 1.2;
          g.beginPath();
          g.moveTo(a[0], a[1] - 1);
          g.lineTo(e[0]!, e[1]! - 1);
          g.stroke();
        }
        if (f < 0.998) {
          const s0 = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
          g.strokeStyle = "rgba(100,116,139,.6)";
          g.lineWidth = 1.25;
          g.setLineDash([2, 6]);
          g.lineDashOffset = -t * 18;
          g.beginPath();
          g.moveTo(s0[0]!, s0[1]!);
          g.lineTo(b[0], b[1]);
          g.stroke();
          g.setLineDash([]);
        }
      }

      // stations, back to front
      for (let i = 0; i < N; i++) platform(i, ss[i] ?? "todo", lift[i]!, i === fo || i === hov, t, calm);

      // the light-pulse packet, over the conduit and the station it has reached
      const [px, py] = at(P);
      const live1 = !settled || now >= 0;
      if (live1) {
        const pr = g.createRadialGradient(px, py, 0, px, py, 15);
        pr.addColorStop(0, "rgba(255,255,255,.95)");
        pr.addColorStop(0.35, "rgba(245,165,36,.55)");
        pr.addColorStop(1, "rgba(245,165,36,0)");
        g.fillStyle = pr;
        g.fillRect(px - 16, py - 16, 32, 32);
        g.fillStyle = "#ffffff";
        g.strokeStyle = AMBER;
        g.lineWidth = 1.5;
        g.beginPath();
        g.arc(px, py, 3.4, 0, TAU);
        g.fill();
        g.stroke();
      }

      if (!calm || !settled) raf = requestAnimationFrame(frame);
      else last = 0;
    };
    const wake = () => {
      if (!raf) raf = requestAnimationFrame(frame);
    };
    kick.current = wake;

    // pointer: the front-most station under it
    const which = (e: PointerEvent) => {
      const r = c.getBoundingClientRect();
      const x = e.clientX - r.left;
      const y = e.clientY - r.top;
      const d = depth();
      for (let i = N - 1; i >= 0; i--) {
        const [sx, sy] = C[i]!;
        const yb = sy - lift[i]! + d / 2;
        if (Math.abs(x - sx) / tw + Math.abs(y - yb) / (th() + d / 2) <= 1.05) return i;
      }
      return -1;
    };
    const move = (e: PointerEvent) => {
      const i = which(e);
      if (i === hov) return;
      hov = i;
      c.style.cursor = i >= 0 ? "pointer" : "";
      cb.current.onPeek?.(i >= 0 ? i : null);
      wake();
    };
    const leave = () => {
      hov = -1;
      c.style.cursor = "";
      cb.current.onPeek?.(null);
      wake();
    };
    const down = (e: PointerEvent) => {
      const i = which(e);
      if (i >= 0) {
        ripple[i] = 1;
        cb.current.onPick?.(i);
        wake();
      }
    };
    const ro = new ResizeObserver(() => {
      fit();
      wake();
    });
    ro.observe(c);
    c.addEventListener("pointermove", move, { passive: true });
    c.addEventListener("pointerleave", leave);
    c.addEventListener("pointerdown", down);
    fit();
    wake();
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      c.removeEventListener("pointermove", move);
      c.removeEventListener("pointerleave", leave);
      c.removeEventListener("pointerdown", down);
    };
  }, []);

  useEffect(() => kick.current(), [status, focus, active, still]);

  return <canvas ref={cv} aria-hidden="true" className="block aspect-[10/11] w-full touch-pan-y" />;
}
