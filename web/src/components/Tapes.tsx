import { useEffect, useRef } from "react";
import { motion, useMotionValue, useSpring, useTransform } from "framer-motion";
import data, { OFFERED, type ArmKey, type CandKey } from "../data";
import { ARM_NAME, ARM_ORDER, PLANS } from "../lib/tape";
import { drawArm, fitCanvas, readPalette, type Palette } from "../lib/draw";
import { fmt, ms, useReducedMotion } from "../lib/hooks";

// Spring for the raised marks: slightly under-damped, so a mark settles with a small give instead of stopping dead.
const STIFFNESS = 260;
const DAMPING = 17;
const REACH = 64; // CSS pixels either side of the pointer that rise
const TIP_W = 248; // tooltip width, CSS pixels

export interface Tip {
  arm: ArmKey;
  i: number;
  left: number;
  top: number;
}

/**
 * Three tapes of 600 requests (broken release, control, candidate), each with its own large counter.
 * The canvas is a picture; the numbers beside it are real text. `pos` is how many requests the replay has reached.
 * With `lift` on (fine pointer, motion allowed), marks near the mouse rise on a spring and a tooltip names the request.
 * That is all the pointer does: it never changes the replay position or any result.
 */
export function TapeRows({ cand, pos, showWrong, lift = false }: { cand: CandKey; pos: number; showWrong: boolean; lift?: boolean }) {
  const reduced = useReducedMotion();
  const live = lift && !reduced;
  const refs = useRef<Record<ArmKey, HTMLCanvasElement | null>>({ B: null, C: null, F: null });
  const wrap = useRef<HTMLDivElement>(null);
  const hover = useRef<{ arm: ArmKey; x: number } | null>(null);
  const sim = useRef<Record<ArmKey, { x: Float32Array; v: Float32Array }>>({
    B: { x: new Float32Array(OFFERED), v: new Float32Array(OFFERED) },
    C: { x: new Float32Array(OFFERED), v: new Float32Array(OFFERED) },
    F: { x: new Float32Array(OFFERED), v: new Float32Array(OFFERED) },
  });
  const raf = useRef(0);
  const last = useRef(0);
  const pal = useRef<Palette | null>(null);
  const tipApi = useRef<TipApi | null>(null);
  const at = Math.min(Math.max(0, Math.round(pos)), OFFERED);
  const done = at >= OFFERED;
  const latest = useRef({ cand, at, showWrong, live });
  latest.current = { cand, at, showWrong, live };

  // One frame: advance the springs (only when live), paint, and keep going while anything is still moving.
  const frameRef = useRef((_ts: number) => {});
  frameRef.current = (ts: number) => {
    raf.current = 0;
    pal.current ??= readPalette();
    const s = latest.current;
    const dt = last.current ? Math.min(0.032, (ts - last.current) / 1000) : 1 / 60;
    last.current = ts;
    let moving = false;
    for (const a of ARM_ORDER) {
      const c = refs.current[a];
      const g = c?.getContext("2d");
      if (!c || !g) continue;
      const { w, h, d } = fitCanvas(c);
      const st = sim.current[a];
      if (s.live) {
        const cw = c.clientWidth || 1;
        const hv = hover.current?.arm === a ? hover.current.x : null;
        for (let i = 0; i < OFFERED; i++) {
          const k = hv === null ? 0 : Math.max(0, 1 - Math.abs(((i + 0.5) * cw) / OFFERED - hv) / REACH);
          const target = k * k;
          const x = st.x[i] ?? 0;
          let v = st.v[i] ?? 0;
          v += (STIFFNESS * (target - x) - DAMPING * v) * dt;
          st.v[i] = v;
          st.x[i] = x + v * dt;
          if (Math.abs(v) > 0.003 || Math.abs(target - x) > 0.003) moving = true;
        }
      }
      drawArm(g, w, h, d, PLANS[s.cand][a], { pos: s.at, showWrong: s.showWrong, lift: s.live ? st.x : null }, pal.current);
    }
    if (moving) raf.current = requestAnimationFrame((t) => frameRef.current(t));
    else last.current = 0;
  };
  const schedule = () => {
    if (!raf.current) raf.current = requestAnimationFrame((t) => frameRef.current(t));
  };

  useEffect(() => {
    schedule();
  }, [cand, at, showWrong, live]);

  useEffect(() => {
    const ro = new ResizeObserver(schedule);
    for (const c of Object.values(refs.current)) if (c) ro.observe(c);
    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf.current);
      raf.current = 0;
    };
  }, []);

  useEffect(() => {
    if (!live) {
      hover.current = null;
      tipApi.current?.hide();
    }
  }, [live]);

  const onMove = (a: ArmKey) => (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!live || e.pointerType === "touch") return;
    const c = e.currentTarget;
    const r = c.getBoundingClientRect();
    const x = Math.min(Math.max(0, e.clientX - r.left), r.width);
    hover.current = { arm: a, x };
    schedule();
    const i = Math.min(OFFERED - 1, Math.floor((x / Math.max(1, r.width)) * OFFERED));
    const box = wrap.current?.getBoundingClientRect();
    if (!box) return;
    const centre = ((i + 0.5) / OFFERED) * r.width + (r.left - box.left);
    const left = Math.min(Math.max(TIP_W / 2, centre), box.width - TIP_W / 2);
    const top = r.top - box.top;
    const s = latest.current;
    tipApi.current?.show({ arm: a, i, left, top }, { cand: s.cand, at: s.at, showWrong: s.showWrong });
  };
  const onLeave = () => {
    hover.current = null;
    tipApi.current?.hide();
    schedule();
  };

  return (
    <div ref={wrap} className="relative">
      {ARM_ORDER.map((a) => {
        const plan = PLANS[cand][a];
        const arm = data.candidates[cand].arms[a];
        const failed = plan.failedBy[at] ?? 0;
        const wrong = plan.wrongBy[at] ?? 0;
        const label = `${ARM_NAME[a].title}, release ${arm.release}: ${at} of ${OFFERED} requests offered, ${failed} failed${showWrong ? `, ${wrong} charged a different amount` : ""}.`;
        return (
          <div key={a} className="border-t border-rule pb-2.5 pt-2 last:border-b">
            <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-0.5">
              <div className="flex flex-wrap items-baseline gap-x-3">
                <b className="text-[1.25rem] font-semibold">{ARM_NAME[a].title}</b>
                <code>{arm.release}</code>
                <span className="hidden text-[0.9375rem] text-ink-2 story:inline">{ARM_NAME[a].sub}</span>
              </div>
              <div className="flex flex-wrap items-baseline gap-x-6">
                <Fig value={failed} label="failed" bad={failed > 0} />
                {a === "F" && showWrong ? <Fig value={wrong} label="charged a different amount" bad={wrong > 0} /> : null}
                {done ? <span className="text-sm text-ink-2">p95 {ms(arm.p95_us)}</span> : null}
              </div>
            </div>
            <canvas
              ref={(el) => {
                refs.current[a] = el;
              }}
              role="img"
              aria-label={label}
              onPointerMove={onMove(a)}
              onPointerLeave={onLeave}
              className="-mt-3 block h-[90px] w-full"
            />
          </div>
        );
      })}
      <TipOverlay api={tipApi} />
    </div>
  );
}

export interface TipCtx {
  cand: CandKey;
  /** requests the replay has reached */
  at: number;
  showWrong: boolean;
}
export interface TipApi {
  show(t: Tip, c: TipCtx): void;
  hide(): void;
}

/** True glass, for the inspector only (and the floating HUD pills): never on big or scrolling surfaces. */
export const GLASS = "surface-glass";

/**
 * What the tooltip says about one mark. The recorded run keeps per-arm totals (failed, mismatches, p95), not a row per request,
 * so the status of an individual mark is where the illustrative tape put it and the latency shown is the arm's recorded p95.
 */
export function describeRequest(t: { arm: ArmKey; i: number }, c: TipCtx) {
  const plan = PLANS[c.cand][t.arm];
  const arm = data.candidates[c.cand].arms[t.arm];
  const reached = t.i < c.at;
  const failed = plan.fail[t.i] === 1;
  const wrong = plan.wrong[t.i] === 1;
  const status = !reached ? "Not replayed yet" : failed ? "Failed" : wrong && c.showWrong ? "Answered, charged a different amount" : "Answered";
  const ledger = !reached
    ? null
    : failed
      ? "No charge to compare"
      : t.arm !== "F"
        ? "Not checked on this arm"
        : !c.showWrong
          ? "Not checked yet"
          : wrong
            ? "Mismatch"
            : "Match";
  return {
    req: `Request ${fmt(t.i + 1)}`,
    arm: ARM_NAME[t.arm].title,
    status,
    statusBad: reached && failed,
    ledger,
    ledgerBad: ledger === "Mismatch",
    p95: `p95 ${ms(arm.p95_us)}`,
  };
}

/**
 * The inspector tooltip. It is driven through `api` and writes straight to its own DOM nodes, so moving the pointer (or the 3D
 * stage's frame loop) never sets React state or re-renders anything. Text goes in as textContent.
 */
export function TipOverlay({ api, dock = false }: { api: { current: TipApi | null }; dock?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const req = useRef<HTMLElement>(null);
  const armEl = useRef<HTMLSpanElement>(null);
  const status = useRef<HTMLElement>(null);
  const ledgerDt = useRef<HTMLElement>(null);
  const ledgerDd = useRef<HTMLElement>(null);
  const p95 = useRef<HTMLElement>(null);

  useEffect(() => {
    api.current = {
      show(t, c) {
        const b = box.current;
        if (!b || !req.current || !armEl.current || !status.current || !ledgerDt.current || !ledgerDd.current || !p95.current) return;
        const d = describeRequest(t, c);
        req.current.textContent = d.req;
        armEl.current.textContent = d.arm;
        status.current.textContent = d.status;
        status.current.className = d.statusBad ? "m-0 font-semibold text-bad" : "m-0";
        ledgerDt.current.hidden = d.ledger === null;
        ledgerDd.current.hidden = d.ledger === null;
        ledgerDd.current.textContent = d.ledger ?? "";
        ledgerDd.current.className = d.ledgerBad ? "m-0 font-semibold text-bad" : "m-0";
        p95.current.textContent = d.p95;
        if (!dock) {
          const w = b.parentElement?.clientWidth ?? 0;
          const left = w > TIP_W ? Math.min(Math.max(TIP_W / 2, t.left), w - TIP_W / 2) : t.left;
          b.style.transform = `translate(${left - TIP_W / 2}px, calc(${t.top}px - 100% - 2px))`;
        }
        b.style.opacity = "1";
      },
      hide() {
        if (box.current) box.current.style.opacity = "0";
      },
    };
    return () => {
      api.current = null;
    };
  }, [api, dock]);

  // Docked (the hero stage): the card sits in the open bay between the two HUD cards and never moves, so it cannot cover their text.
  // The width is whatever the bay leaves, between 12rem and 17rem. Free-floating (the flat tapes): it follows the mark.
  return (
    <div
      ref={box}
      aria-hidden="true"
      className={`pointer-events-none absolute rounded-xl p-3 text-sm leading-snug ${GLASS} ${dock ? "top-5 z-40" : "left-0 top-0 z-20 will-change-transform"}`}
      style={
        dock
          ? ({
              // --bay is the open width between the left and right HUD cards (30rem/36vw and 22rem/28vw, 12px air each side)
              "--bay": "calc(100% - 2 * var(--gutter) - min(30rem, 36vw) - min(22rem, 28vw) - 24px)",
              left: "calc(var(--gutter) + min(30rem, 36vw) + 12px + max(0px, (var(--bay) - 17rem) / 2))",
              width: "min(17rem, var(--bay))",
              opacity: 0,
              transition: "opacity 120ms ease-out",
            } as React.CSSProperties)
          : { width: TIP_W, opacity: 0, transition: "transform 90ms ease-out, opacity 90ms ease-out" }
      }
    >
      <div className="flex items-baseline justify-between gap-3">
        <b ref={req} className="font-semibold tabular-nums" />
        <span ref={armEl} className="text-ink-2" />
      </div>
      <dl className="m-0 mt-1.5 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5">
        <dt className="text-ink-2">Status</dt>
        <dd ref={status} className="m-0" />
        <dt ref={ledgerDt} className="text-ink-2">
          Ledger
        </dt>
        <dd ref={ledgerDd} className="m-0" />
        <dt className="text-ink-2">Latency</dt>
        <dd ref={p95} className="m-0 tabular-nums" />
      </dl>
      <p className="mb-0 mt-1.5 max-w-none border-t border-neutral-200 pt-1.5 text-ink-2">
        Per-request latency is not recorded; this is the arm’s p95. Which mark failed is illustrative.
      </p>
    </div>
  );
}

/** The three arms as readouts: name, release, and the same counters the tapes show. Real text; the 3D stage is only a picture. */
export function ArmReadouts({ cand, pos, showWrong }: { cand: CandKey; pos: number; showWrong: boolean }) {
  const at = Math.min(Math.max(0, Math.round(pos)), OFFERED);
  return (
    <ul className="m-0 list-none p-0">
      {ARM_ORDER.map((a) => {
        const plan = PLANS[cand][a];
        const arm = data.candidates[cand].arms[a];
        const failed = plan.failedBy[at] ?? 0;
        const wrong = plan.wrongBy[at] ?? 0;
        return (
          <li key={a} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5 border-t border-rule py-2 first:border-t-0 first:pt-0 last:pb-0">
            <div className="flex flex-wrap items-baseline gap-x-2.5">
              <b className="text-[1.0625rem] font-semibold">{ARM_NAME[a].title}</b>
              <code>{arm.release}</code>
            </div>
            <div className="flex flex-wrap items-baseline gap-x-5">
              <Fig value={failed} label="failed" bad={failed > 0} />
              {a === "F" && showWrong ? <Fig value={wrong} label="charged differently" bad={wrong > 0} /> : null}
              {at >= OFFERED ? <span className="text-sm text-ink-2">p95 {ms(arm.p95_us)}</span> : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/** A large tabular figure with a small label. Brick when it counts something that went wrong; the label says what it is. */
export function Fig({ value, label, bad }: { value: number; label: string; bad: boolean }) {
  return (
    <span className="inline-flex items-baseline gap-2">
      <b className={`text-[2.5rem] font-light leading-none tracking-[-0.03em] tabular-nums ${bad ? "text-bad" : "text-ink"}`}>
        <Roll value={value} />
      </b>
      <span className="text-sm text-ink-2">{label}</span>
    </span>
  );
}

/** A whole number that rolls up to its value on a spring (no overshoot, so it never shows a count it did not reach). */
function Roll({ value }: { value: number }) {
  const reduced = useReducedMotion();
  const target = useMotionValue(reduced ? value : 0);
  const spring = useSpring(target, { stiffness: 120, damping: 24, mass: 0.7 });
  const text = useTransform(spring, (v) => fmt(Math.round(v)));
  useEffect(() => {
    if (reduced) {
      target.jump(value);
      spring.jump(value);
    } else target.set(value);
  }, [value, reduced, target, spring]);
  return <motion.span>{text}</motion.span>;
}

export function Legend() {
  return (
    <p className="m-0 flex max-w-none flex-wrap gap-x-6 gap-y-1 text-sm text-ink-2" aria-hidden="true">
      <span>
        <i className="mr-1.5 inline-block h-3.5 w-[3px] bg-ink align-[-2px]" />
        answered
      </span>
      <span>
        <i className="mr-1.5 inline-block h-3.5 w-[3px] bg-bad align-[-2px]" />
        failed
      </span>
      <span>
        <i className="mr-2 inline-block size-[9px] rotate-45 border-2 border-bad align-[0]" />
        answered, but the basket was charged a different amount
      </span>
    </p>
  );
}

/** Key for the 3D stage: what each kind of slab means. Shape and material carry it as well as colour. */
const SWATCH: Record<"white" | "brick" | "chrome" | "low", { h: number; front: string; side: string; top: string }> = {
  white: { h: 15, front: "#f4f5f7", side: "#c5cad2", top: "#ffffff" },
  brick: { h: 7, front: "#b8473a", side: "#8c2d22", top: "#e08a7d" },
  chrome: { h: 15, front: "#aeb4bd", side: "#7d848f", top: "#f6f7f9" },
  low: { h: 3, front: "#e4e6ea", side: "#c3c7ce", top: "#ffffff" },
};

/** One miniature oblique-isometric slab, shaded like the stage: lit front, darker side face, bright cap. Decorative. */
function Swatch({ kind }: { kind: keyof typeof SWATCH }) {
  const s = SWATCH[kind];
  const y = 20 - s.h;
  return (
    <svg width="18" height="22" viewBox="0 0 18 22" aria-hidden="true" className="shrink-0">
      <rect x="2" y={y} width="8" height={s.h} fill={s.front} />
      <polygon points={`10,${y} 14,${y - 3} 14,${20 - 3} 10,20`} fill={s.side} />
      <polygon points={`2,${y} 10,${y} 14,${y - 3} 6,${y - 3}`} fill={s.top} />
      <rect x="2" y={y} width="8" height="1" fill="#ffffff" opacity="0.85" />
    </svg>
  );
}

/** Key for the 3D stage: what each kind of slab means. Shape and material carry it as well as colour. One scannable bar of badges. */
export function Legend3D() {
  const items: [keyof typeof SWATCH, string, string][] = [
    ["white", "Tall white slab", "answered"],
    ["brick", "Short brick slab", "failed"],
    ["chrome", "Tall chrome slab", "answered, charged a different amount"],
    ["low", "Low slab", "not replayed yet"],
  ];
  return (
    <ul className="m-0 flex list-none flex-wrap gap-2 p-0 text-[0.8125rem] leading-none" aria-label="Key to the stage picture">
      {items.map(([k, name, what]) => (
        <li key={k} className="well inline-flex items-center gap-2 rounded-full py-1.5 pl-2.5 pr-3.5">
          <Swatch kind={k} />
          <span>
            <b className="font-semibold text-ink">{name}</b> <span className="text-ink-2">{what}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** The verdict for a candidate, in words. */
export function verdictText(cand: CandKey): { label: string; tone: "bad" | "ok"; body: string } {
  const run = data.candidates[cand];
  const f = run.arms.F;
  const b = run.arms.B;
  if (run.decision === "REFUSED") {
    const m = run.mismatch;
    const first = m ? ` The first: ${fmt(m.actual)} charged, ${fmt(m.expected)} expected.` : "";
    const green = f.failed === 0 ? `${f.release} answered every request, so a dashboard shows green. ` : `${f.release} failed ${f.failed} of ${f.offered} requests. `;
    return {
      label: "Refused",
      tone: "bad",
      body: `${green}${f.discrepancies} baskets were charged a different amount than the ledger says.${first} Failed rule: ${run.failedRules.join(", ")}.`,
    };
  }
  const ratio = f.p95_us / run.healthyP95us;
  return {
    label: "Verified by replay",
    tone: "ok",
    body: `${f.release} failed ${f.failed} of ${f.offered} requests (the broken release failed ${b.failed}) and every basket matched the ledger. Its p95 was ${ms(f.p95_us)}, ${ratio.toFixed(2)} times the healthy baseline. A person can now approve it. Verifying does not apply it.`,
  };
}
