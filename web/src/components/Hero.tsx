import { useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import data, { OFFERED, type CandKey } from "../data";
import { fmt, useMedia, useReducedMotion, useSweep } from "../lib/hooks";
import { Choice } from "./Controls";
import { Path } from "./Section";
import { ArmReadouts, Legend, Legend3D, TapeRows, verdictText } from "./Tapes";
import IsoStage from "./IsoStage";

const run = data.candidates.v1r;
const next = data.rounds[1];
const nextCand = next?.candidate?.candidate ?? "the next candidate";
const m = run.mismatch;

// Where the pinned stage sits below the top of the window (ruler 14 + nav 56 + a little air). Keep in step with `story:top-[84px]`.
const STAGE_TOP = 84;
// Scroll progress (0..1 over the pinned stretch) at which steps 2, 3 and 4 begin.
const C1 = 0.12;
const C2 = 0.56;
const C3 = 0.74;
// Where each step chip scrolls to.
const TARGET = [0.02, C1 + 0.03, C2 + 0.03, C3 + 0.04];

const STEPS = [
  {
    id: "break",
    name: "Checkout breaks",
    title: "The rollback looks green",
    body: `Release ${run.arms.B.release} fails ${run.arms.B.failed} of ${OFFERED} checkouts. Rolling back to ${run.arms.F.release} answers every request, so the error rate falls to zero.`,
  },
  {
    id: "replay",
    name: "Replay",
    title: "Same requests, three releases",
    body: `The broken release, the broken release again as a control, and the candidate each get the same ${OFFERED} requests, against a real PostgreSQL.`,
  },
  {
    id: "ledger",
    name: "Ledger check",
    title: "A ledger recomputes every basket",
    body: `${run.arms.F.release} answered every request. An independent oracle says ${run.arms.F.discrepancies} of ${OFFERED} baskets were charged a different amount.`,
  },
  {
    id: "verdict",
    name: "Verdict",
    title: "Refused, then the next candidate",
    body: `The verifier refuses ${run.arms.F.release} on the ledger check alone. The agent opens a child incident, excludes it, and tries ${nextCand}.`,
  },
] as const;

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/**
 * The hero and the story are one instrument: the headline, then three tapes at full width, pinned while the page scroll
 * walks through four steps (checkout breaks, replay, ledger check, verdict) and ending in the candidate toggle and scrubber.
 * Scroll only moves a marker through recorded data (a scroll listener on a sticky stage: no scroll lock, no hijacking).
 * Narrow screens and reduced motion get the same stage in the page flow, with the step buttons doing the walking.
 */
export default function Hero() {
  const reduced = useReducedMotion();
  const wide = useMedia("(min-width: 61.25rem)");
  const scrollMode = wide && !reduced;
  const use3d = scrollMode;
  const [step, setStep] = useState(0);
  const [cand, setCand] = useState<CandKey>("v1r");
  const [scrollPos, setScrollPos] = useState(OFFERED);
  const [override, setOverride] = useState(false); // the person took the scrubber, so scroll stops driving the position
  const sw = useSweep(reduced);
  const wrapRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  // the strip lives in the bay between the HUD cards and the dock: measure both so the canvas never runs under either
  const hudL = useRef<HTMLDivElement>(null);
  const hudR = useRef<HTMLDivElement>(null);
  const dock = useRef<HTMLDivElement>(null);
  const [bay, setBay] = useState({ top: 190, bottom: 170 });
  const stRef = useRef<{ start: number; end: number } | null>(null);
  const lastStep = useRef(0);

  // Switching between scroll mode and manual mode starts the story over in a known state.
  useEffect(() => {
    const els = [hudL.current, hudR.current, dock.current];
    if (!els[0]) return;
    const measure = () => {
      const h = (e: HTMLElement | null) => e?.offsetHeight ?? 0;
      const top = 20 + Math.max(h(hudL.current), h(hudR.current)) + 14;
      const bottom = 20 + h(dock.current) + 14;
      setBay((b) => (Math.abs(b.top - top) < 2 && Math.abs(b.bottom - bottom) < 2 ? b : { top, bottom }));
    };
    const ro = new ResizeObserver(measure);
    for (const e of els) if (e) ro.observe(e);
    measure();
    return () => ro.disconnect();
  }, [use3d]);

  useEffect(() => {
    lastStep.current = 0;
    setStep(0);
    setCand("v1r");
    setOverride(false);
    setScrollPos(OFFERED);
    sw.setPos(OFFERED);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scrollMode]);

  useEffect(() => {
    if (!scrollMode) return;
    const wrap = wrapRef.current;
    const stage = stageRef.current;
    if (!wrap || !stage) return;
    // Where the pinned stretch begins and ends in page coordinates, and the progress through it (0..1) from window.scrollY.
    let raf = 0;
    const measure = () => {
      const top = wrap.getBoundingClientRect().top + window.scrollY;
      stRef.current = { start: top - STAGE_TOP, end: top + wrap.offsetHeight - (STAGE_TOP + stage.offsetHeight) };
    };
    const update = () => {
      raf = 0;
      const t = stRef.current;
      if (!t) return;
      const p = clamp01((window.scrollY - t.start) / Math.max(1, t.end - t.start));
      const s = p < C1 ? 0 : p < C2 ? 1 : p < C3 ? 2 : 3;
      if (s !== lastStep.current) {
        lastStep.current = s;
        setOverride(false);
        if (s < 3) setCand("v1r");
      }
      setStep(s);
      setScrollPos(Math.round(clamp01((p - C1) / (C2 - C1)) * OFFERED));
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update);
    };
    const onSize = () => {
      measure();
      onScroll();
    };
    measure();
    update();
    window.addEventListener("scroll", onScroll, { passive: true });
    const ro = new ResizeObserver(onSize);
    ro.observe(wrap);
    ro.observe(stage);
    window.addEventListener("resize", onSize);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onSize);
      stRef.current = null;
    };
  }, [scrollMode]);

  const pos = !scrollMode || override ? sw.pos : step === 1 ? scrollPos : OFFERED;

  const go = (i: number) => {
    if (scrollMode) {
      const t = stRef.current;
      if (!t) return;
      window.scrollTo({ top: t.start + (TARGET[i] ?? 0) * (t.end - t.start), behavior: "smooth" });
      return;
    }
    setStep(i);
    if (i < 3) setCand("v1r");
    if (i === 1) sw.play();
    else sw.setPos(OFFERED);
  };
  const choose = (c: CandKey) => {
    setCand(c);
    setOverride(true);
    sw.play();
  };
  const replay = () => {
    setOverride(true);
    sw.play();
  };
  const scrub = (v: number) => {
    setOverride(true);
    sw.setPos(v);
  };

  const cur = STEPS[step] ?? STEPS[0];
  const verdict = verdictText(cand);
  const showVerdictBody = step === 3 && cand !== "v1r";
  const wrongOn = step >= 2;

  // The same pieces serve both stages: the 3D scene (wide screens, motion allowed, WebGL present) and the flat tapes (everything else).
  const chips = (
    <ol className="switchboard m-0 flex list-none flex-wrap gap-1 p-1" aria-label="Story steps">
      {STEPS.map((s, i) => (
        <li key={s.id}>
          <button
            type="button"
            className="switch-key"
            aria-current={i === step ? "step" : undefined}
            data-verdict={i === 3 && step === 3 && pos >= OFFERED ? (verdict.tone === "ok" ? "pass" : "refuse") : undefined}
            onClick={() => go(i)}
          >
            {i === step ? <motion.span layoutId="switch-pill" className="switch-pill" transition={{ type: "spring", stiffness: 480, damping: 38 }} /> : null}
            <i className="led-dot" aria-hidden="true" />
            <span className="relative">
              {i + 1}. {s.name}
            </span>
          </button>
        </li>
      ))}
    </ol>
  );
  const mismatch =
    step === 2 && m ? (
      <dl className="m-0 grid max-w-md grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-0.5 border-t border-ink pt-2">
        <dt className="text-sm text-ink-2">Check</dt>
        <dd className="m-0 mono">{m.check}</dd>
        <dt className="text-sm text-ink-2">First request</dt>
        <dd className="m-0 mono">{m.req}</dd>
        <dt className="text-sm text-ink-2">Ledger says</dt>
        <dd className="m-0 tabular-nums">{fmt(m.expected)} minor units</dd>
        <dt className="text-sm text-ink-2">Charged</dt>
        <dd className="m-0 font-semibold tabular-nums text-bad">{fmt(m.actual)} minor units</dd>
      </dl>
    ) : null;
  const stamp =
    step === 3 && pos >= OFFERED ? (
      <div key={cand} className={`stamp stamp-press ${verdict.tone === "bad" ? "text-bad" : "text-ok"}`}>
        {verdict.label}
      </div>
    ) : null;
  const controls = (
    <>
      <Choice
        label="Candidate fix"
        value={cand}
        onChange={choose}
        options={[
          { value: "v1r", label: "Roll back to v1r" },
          { value: "v2fix", label: "Ship v2fix" },
        ]}
      />
      <button type="button" className="btn btn-solid" onClick={sw.playing ? sw.stop : replay}>
        {sw.playing ? "Pause replay" : "Replay"}
      </button>
      <div className="flex min-w-[14rem] flex-1 items-center gap-3">
        <label htmlFor="scrub" className="sr-only">
          Position in the replay, from request 0 to {OFFERED}
        </label>
        <input id="scrub" type="range" className="scrub" min={0} max={OFFERED} step={1} value={pos} onChange={(e) => scrub(Number(e.target.value))} />
        <output htmlFor="scrub" className="mono min-w-[10ch] whitespace-nowrap text-right">
          {pos} / {OFFERED}
        </output>
      </div>
    </>
  );
  const note = (
    <aside className="note max-w-none">
      <p className="m-0 max-w-[110ch] text-[0.8125rem] leading-snug text-ink-2">
        Counts, releases and p95 are from <Path>{String(data.sources.live)}</Path>. Where a failed request falls on a tape is drawn from a fixed
        seed, so positions are illustrative, and so is the 3D picture of them. Scroll only moves the marker. Built for Homingo Hackathon Edition 01,
        track B3. All data is synthetic and the payment provider is a stub.
      </p>
    </aside>
  );

  return (
    <section id="story" aria-labelledby="top-h">
      <div id="top" className="frame" style={{ paddingTop: "clamp(24px, 3vw, 40px)" }}>
        <h1 id="top-h" className="display-hero max-w-[16ch]">
          Check the fix before it ships.
        </h1>
        <p className="mt-5 max-w-[46ch] text-[1.25rem] leading-snug">
          Replay the fix against the traffic that broke checkout. Check every charge against a ledger. Then ask a person.
        </p>
      </div>

      {use3d ? (
        <>
        <div ref={wrapRef} className="mt-6" style={{ minHeight: "calc(var(--stage-h) + 330vh)" }}>
          <div ref={stageRef} className="sticky top-[84px]" style={{ height: "var(--stage-h)" }}>
            <IsoStage live={{ cand, pos, showWrong: wrongOn }} inset={bay}>
              <div ref={hudL} className="absolute left-[var(--gutter)] top-5 w-[min(30rem,36vw)]">
                <div className="surface-glass pointer-events-auto rounded-[20px] p-5" aria-label="Failures per release at this point in the replay" role="group">
                  <ArmReadouts cand={cand} pos={pos} showWrong={wrongOn} />
                </div>
              </div>
              <div ref={hudR} className="absolute right-[var(--gutter)] top-5 w-[min(22rem,28vw)]">
                <div className="surface-glass pointer-events-auto rounded-[20px] p-5">
                  <div>
                    <h3 className="text-[1.5rem] font-light leading-tight tracking-[-0.03em]">{showVerdictBody ? verdict.label : cur.title}</h3>
                    <p className="mb-0 mt-2 text-[1rem] leading-snug">{showVerdictBody ? verdict.body : cur.body}</p>
                  </div>
                  {mismatch ? <div className="mt-3">{mismatch}</div> : null}
                  {stamp ? <div className="mt-3">{stamp}</div> : null}
                </div>
              </div>
              <div ref={dock} className="absolute inset-x-[var(--gutter)] bottom-5">
                <div className="chrome-bezel brushed pointer-events-auto">
                  <div className="surface-glass rounded-[20px] px-4 pb-3 pt-3">
                    <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
                      {chips}
                      {step === 3 ? <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-6 gap-y-2">{controls}</div> : null}
                    </div>
                    <div className="mt-3 hidden min-[1100px]:block">
                      <Legend3D />
                    </div>
                  </div>
                </div>
              </div>
            </IsoStage>
          </div>
        </div>
        <div className="frame pt-4">{note}</div>
        </>
      ) : (
        <div className="frame">
          <div ref={wrapRef} className="mt-4" style={scrollMode ? { minHeight: "calc(100dvh + 380vh)" } : undefined}>
            <div
              ref={stageRef}
              className={`flex flex-col ${scrollMode ? "sticky top-[84px] bg-paper" : ""}`}
              style={scrollMode ? { minHeight: "calc(100dvh - 100px)" } : undefined}
            >
              <TapeRows cand={cand} pos={pos} showWrong={wrongOn} lift={wide} />
              <div className="mt-3 flex flex-wrap items-center justify-between gap-x-8 gap-y-3">
                {chips}
                <Legend />
              </div>

              <div className="mt-4 grid gap-x-12 gap-y-4 story:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
                <div role={scrollMode ? undefined : "status"} aria-live={scrollMode ? undefined : "polite"}>
                  <h3 className="text-[1.75rem] font-light leading-tight tracking-[-0.02em]">{showVerdictBody ? verdict.label : cur.title}</h3>
                  <p className="mb-0 mt-2 max-w-[54ch]">{showVerdictBody ? verdict.body : cur.body}</p>
                </div>
                <div className="min-h-[4rem]">
                  {mismatch}
                  {stamp}
                  {!scrollMode && step === 1 ? (
                    <button type="button" className="btn btn-solid" onClick={sw.playing ? sw.stop : sw.play}>
                      {sw.playing ? "Pause replay" : "Replay"}
                    </button>
                  ) : null}
                </div>
              </div>

              {step === 3 || scrollMode ? (
                <div className={`mt-4 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-rule pt-3 ${step === 3 ? "" : "invisible"}`}>{controls}</div>
              ) : null}

              <div className="mt-auto pt-3">{note}</div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
