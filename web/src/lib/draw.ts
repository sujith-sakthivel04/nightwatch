import { OFFERED } from "../data";
import type { ArmPlan } from "./tape";

export interface Palette {
  ink: string;
  ink2: string;
  bad: string;
  rule: string;
  ok: string;
}

/** Reads the design tokens at draw time so the canvas and the CSS cannot drift apart. */
export function readPalette(): Palette {
  const s = getComputedStyle(document.documentElement);
  const g = (n: string) => s.getPropertyValue(n).trim();
  return { ink: g("--color-ink"), ink2: g("--color-ink-2"), bad: g("--color-bad"), rule: g("--color-rule"), ok: g("--color-ok") };
}

export function fitCanvas(c: HTMLCanvasElement): { w: number; h: number; d: number } {
  const r = c.getBoundingClientRect();
  const d = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(1, Math.round(r.width * d));
  const h = Math.max(1, Math.round(r.height * d));
  if (c.width !== w || c.height !== h) {
    c.width = w;
    c.height = h;
  }
  return { w, h, d };
}

export interface DrawOpts {
  /** how many requests the replay has reached (0..OFFERED) */
  pos: number;
  /** draw the diamonds (baskets charged a different amount); they appear once the ledger check has run */
  showWrong: boolean;
  /** per-mark elevation, 0..1, from the spring simulation in Tapes (length OFFERED), or null for a flat tape */
  lift: Float32Array | null;
}

/** CSS pixels of headroom above the marks, so a raised mark is never clipped. */
export const HEADROOM = 18;
const LIFT_PX = 14; // how far a fully raised mark rises, in CSS pixels
const GROW = 0.22; // a fully raised mark is this much taller
const WIDEN = 1.4; // and this much wider

/**
 * One tape: 600 marks. Answered requests are short ink ticks, failed ones are tall brick ticks, and a request that was
 * answered but charged a different amount carries a diamond underneath. Marks the replay has not reached yet are drawn in
 * the hairline colour, and a head marks where the replay is. Marks near the pointer rise, widen and cast a soft shadow
 * (decoration only: the spring state lives in Tapes, this only draws it).
 */
export function drawArm(g: CanvasRenderingContext2D, W: number, H: number, d: number, p: ArmPlan, o: DrawOpts, pal: Palette): void {
  g.clearRect(0, 0, W, H);
  const step = W / OFFERED;
  const tickW = Math.max(1.2 * d, step * 0.5);
  const failW = Math.max(1.6 * d, step * 0.7);
  const top = HEADROOM * d;
  const u = H - top; // the height the marks are laid out in
  const lifted: number[] = [];
  const mark = (i: number, k: number) => {
    const x = Math.round(i * step) + 0.5 * d;
    const reached = i < o.pos;
    const fail = p.fail[i] === 1;
    const w0 = fail ? failW : tickW;
    const h0 = fail ? u * 0.68 : u * 0.32;
    const y0 = top + (fail ? u * 0.04 : u * 0.4);
    const w = w0 * (1 + WIDEN * k);
    const h = h0 * (1 + GROW * k);
    const y = y0 - (h - h0) - k * LIFT_PX * d;
    g.fillStyle = reached ? (fail ? pal.bad : pal.ink) : pal.rule;
    g.fillRect(x - (w - w0) / 2, y, w, h);
    return { x, y, reached };
  };
  for (let i = 0; i < OFFERED; i++) {
    const k = o.lift?.[i] ?? 0;
    if (k > 0.04) {
      lifted.push(i);
      continue;
    }
    const m = mark(i, Math.max(0, k));
    if (o.showWrong && p.wrong[i]) diamond(g, m.x + step * 0.35, top + u * 0.88, 3.6 * d, m.reached ? pal.bad : pal.rule, 1.8 * d);
  }
  // raised marks last, so they sit above their neighbours, each with a soft shadow
  for (const i of lifted) {
    const k = o.lift?.[i] ?? 0;
    g.save();
    g.shadowColor = `rgba(10,10,10,${(0.22 * Math.min(1, k)).toFixed(3)})`;
    g.shadowBlur = 9 * d * k;
    g.shadowOffsetY = 5 * d * k;
    const m = mark(i, k);
    g.restore();
    if (o.showWrong && p.wrong[i]) diamond(g, m.x + step * 0.35, top + u * 0.88 - k * LIFT_PX * d, 3.6 * d, m.reached ? pal.bad : pal.rule, 1.8 * d);
  }
  if (o.pos > 0 && o.pos < OFFERED) {
    g.fillStyle = pal.ink;
    g.fillRect(Math.round(o.pos * step), top, 2 * d, u);
  }
}

export function diamond(g: CanvasRenderingContext2D, cx: number, cy: number, r: number, color: string, lw: number): void {
  g.strokeStyle = color;
  g.lineWidth = lw;
  g.beginPath();
  g.moveTo(cx, cy - r);
  g.lineTo(cx + r, cy);
  g.lineTo(cx, cy + r);
  g.lineTo(cx - r, cy);
  g.closePath();
  g.stroke();
}
