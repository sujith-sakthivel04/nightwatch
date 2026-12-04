import { useReducer, useRef, useState } from "react";
import { motion, useMotionValueEvent, useScroll } from "motion/react";
import data, { type Round } from "../data";
import { INITIAL, STEP_ORDER, nextLabel, reducePipeline, stepStatus, type StepId } from "../lib/pipeline";
import { fmt, ms, useInView, useMedia, useReducedMotion } from "../lib/hooks";
import { Path, Section } from "./Section";
import { VerificationCore } from "./VerificationCore";

const TITLES: Record<StepId, string> = {
  detect: "Detect",
  localize: "Localize",
  predict: "Predict before probing",
  replay: "Replay",
  decide: "Decide",
};

const EXPLAIN: Record<StepId, string> = {
  detect: "A CUSUM change detector finds the jump in error rate from per-second telemetry, not a dashboard colour.",
  localize: "The alarm is narrowed to a service and route. Errors are split by promo code to see whether they concentrate.",
  predict: "The model proposes hypotheses and registers what it expects before any probe runs. Fixed rules, not the model, judge each prediction.",
  replay: "One frozen workload runs against the broken release, a control and the candidate. An independent oracle recomputes every basket from the ledger.",
  decide: "Verified, refused or inconclusive, recorded in one transaction. Only a verified replay can authorize an action. A refusal opens a child incident that excludes that candidate.",
};

/**
 * The decision pipeline. The run is a state machine (src/lib/pipeline.ts): press the button to move it, and the REFUSED
 * branch opens a child incident that loops back to the start. Clicking a step explains it; that is separate from the run.
 */
export function Pipeline() {
  const reduced = useReducedMotion();
  const [s, dispatch] = useReducer(reducePipeline, INITIAL);
  const [open, setOpen] = useState<StepId | null>(null);
  const round = data.rounds[s.round - 1] ?? data.rounds[0]!;
  const looped = s.phase === "child" || s.round > 1;
  const first = data.rounds[0]!;
  const excluded = data.rounds[1]?.detect?.excluded ?? null;

  // Scroll position through the five steps drives the core and a tick beside the row you have reached.
  // It is only a reading position: it does not move the run above, and the run does not move it.
  const wide = useMedia("(min-width: 61.25rem)");
  const listRef = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({ target: listRef, offset: ["start 62%", "end 50%"] });
  const [reached, setReached] = useState(0);
  useMotionValueEvent(scrollYProgress, "change", (v) => setReached(Math.min(STEP_ORDER.length - 1, Math.max(0, Math.floor(v * STEP_ORDER.length)))));
  const [coreRef, coreInView] = useInView<HTMLDivElement>("200px");

  return (
    <Section
      id="how"
      title="One incident, step by step."
      note={
        <>
          <p>
            Evidence comes from the recorded live run (<Path>{String(data.sources.live)}</Path>): {data.outcome.rounds} rounds, decisions{" "}
            {data.outcome.decisions.join(" then ")}.
          </p>
          {data.honesty.map((h) => (
            <p key={h}>{h}</p>
          ))}
        </>
      }
    >
      <p>The model proposes hypotheses and a candidate. Code with tests behind it decides everything else. Step through the recorded incident, refusal included.</p>

      <div className="mt-5 flex flex-wrap items-center gap-2.5">
        <button type="button" className="btn btn-solid" disabled={s.phase === "done"} onClick={() => dispatch({ type: "next" })}>
          {nextLabel(s)}
        </button>
        <button type="button" className="btn" disabled={s.phase === "idle"} onClick={() => dispatch({ type: "reset" })}>
          Start over
        </button>
        <p className="m-0 text-sm text-ink-2" role="status" aria-live="polite">
          {s.phase === "idle" ? "Not started." : s.phase === "child" ? `Round ${s.round}: ${first.decision.toLowerCase()}. A child incident is open.` : s.phase === "done" ? `Round ${s.round}: ${round.decision === "VERIFIED_REPLAY" ? "verified by replay" : "no further round recorded"}.` : `Round ${s.round}, ${TITLES[s.phase as StepId].toLowerCase()}.`}
        </p>
      </div>

      <div className="mt-6 story:grid story:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] story:gap-x-10">
      <div ref={listRef} className="relative pr-10">
        <ol className="m-0 list-none border-t border-ink p-0">
          {STEP_ORDER.map((id, i) => {
            const status = stepStatus(s, id);
            const isOpen = open === id;
            return (
              <li key={id} className="relative border-b border-rule story:min-h-[17vh]" aria-current={status === "now" ? "step" : undefined}>
                {wide && reached === i ? (
                  <motion.span layoutId="reading-tick" aria-hidden="true" className="absolute -left-3.5 top-[1.35rem] h-3.5 w-[2px] bg-ink" transition={{ type: "spring", stiffness: 420, damping: 36 }} />
                ) : null}
                <h3 className="m-0 font-normal">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-controls={`pipe-${id}`}
                    onClick={() => setOpen(isOpen ? null : id)}
                    className="grid w-full grid-cols-[2.2rem_minmax(0,1fr)_auto] items-baseline gap-x-3 py-4 text-left"
                  >
                    <span className="mono text-ink-2">{i + 1}</span>
                    <span className={`text-[1.75rem] leading-tight tracking-[-0.02em] ${status === "todo" ? "font-light text-ink-2" : "font-normal text-ink"}`}>
                      {TITLES[id]}
                    </span>
                    <span className="text-sm text-ink-2">{status === "now" ? "now" : status === "done" ? "done" : ""}</span>
                  </button>
                </h3>
                {isOpen ? (
                  <div id={`pipe-${id}`} className="pb-5 pl-[3.2rem] text-ink-2">
                    <p>{EXPLAIN[id]}</p>
                    {status === "todo" ? (
                      <p className="text-sm">Evidence appears when the run reaches this step.</p>
                    ) : (
                      <Evidence id={id} round={round} />
                    )}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>

        {s.phase === "child" || s.round > 1 ? (
          <p className="mt-3 max-w-none border-l-2 border-bad pl-3 text-[0.9375rem]">
            <b className="font-semibold text-bad">Refused.</b> {first.candidate?.candidate} failed the ledger check ({first.reason}). A child
            incident opens, {first.candidate?.candidate} is excluded
            {excluded ? ` (recorded: ${excluded.join(", ")})` : ""}, and the run starts again.
          </p>
        ) : null}

        {/* the loop from "decide" back to "detect": drawn only once a refusal has happened */}
        <svg aria-hidden="true" className="pointer-events-none absolute right-0 top-0 h-full w-8" viewBox="0 0 32 100" preserveAspectRatio="none">
          <motion.path
            d="M4 94 H24 V6 H4"
            fill="none"
            stroke="var(--color-bad)"
            strokeWidth={1.5}
            vectorEffect="non-scaling-stroke"
            initial={false}
            animate={{ pathLength: looped ? 1 : 0, opacity: looped ? 1 : 0 }}
            transition={reduced ? { duration: 0 } : { duration: 0.8, ease: "easeOut" }}
          />
        </svg>
      </div>
      {wide ? (
        <div ref={coreRef} className="hidden story:block" aria-hidden="true">
          <div className="sticky top-[112px]">
            <VerificationCore progress={scrollYProgress} active={coreInView} still={reduced} />
            <p className="m-0 mt-1 max-w-none text-sm text-ink-2">
              Step {reached + 1} of {STEP_ORDER.length}: {TITLES[STEP_ORDER[reached] ?? "detect"].toLowerCase()}. An illustration of how far you have read, not data.
            </p>
          </div>
        </div>
      ) : null}
      </div>
    </Section>
  );
}

function Evidence({ id, round }: { id: StepId; round: Round }) {
  const small = "text-sm";
  if (id === "detect") {
    const d = round.detect;
    return (
      <div className={small}>
        <p className="m-0">
          Recorded fields: <span className="mono">mu {d ? d.mu : "n/a"}</span>, <span className="mono">sigma {d ? d.sigma : "n/a"}</span>
          {round.parent ? `. This incident is a follow-up to ${round.parent.slice(0, 8)}.` : "."}
        </p>
      </div>
    );
  }
  if (id === "localize") {
    const l = round.localize;
    if (!l) return <p className={small}>No localization was recorded.</p>;
    const rows = Object.entries(l.split_by_code).sort((a, b) => b[1].err / Math.max(1, b[1].n) - a[1].err / Math.max(1, a[1].n));
    return (
      <div className={`${small} overflow-x-auto`}>
        <p>
          Route <span className="mono">{l.route}</span> on service <span className="mono">{l.service}</span>. Errors by promo code:
        </p>
        <table className="min-w-[18rem]">
          <thead>
            <tr>
              <th scope="col" className="py-1 pr-6 text-left font-semibold">Promo code</th>
              <th scope="col" className="py-1 pr-6 text-left font-semibold">Requests</th>
              <th scope="col" className="py-1 text-left font-semibold">Errors</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([code, v]) => (
              <tr key={code} className="border-t border-rule">
                <th scope="row" className="mono py-1 pr-6 text-left font-normal">{code}</th>
                <td className="py-1 pr-6">{fmt(v.n)}</td>
                <td className={`py-1 ${v.err / Math.max(1, v.n) > 0.5 ? "font-semibold text-bad" : ""}`}>{fmt(v.err)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (id === "predict") {
    const rk = round.ranking;
    return (
      <div className={small}>
        <p>
          {round.hypotheses.length} hypotheses and {round.predictionCount} predictions were registered before the first probe ran. After the probes,
          the leader is <span className="mono">{rk.leader}</span> with {rk.independent_lineages} independent lines of evidence; eliminated:{" "}
          {rk.eliminated.length ? rk.eliminated.join(", ") : "none"}.
        </p>
        <div className="overflow-x-auto">
          <table className="min-w-[34rem]">
            <thead>
              <tr>
                <th scope="col" className="py-1 pr-4 text-left font-semibold">Hypothesis</th>
                <th scope="col" className="py-1 pr-4 text-left font-semibold">Probe and rule</th>
                <th scope="col" className="py-1 pr-4 text-left font-semibold">Result</th>
                <th scope="col" className="py-1 text-left font-semibold">Why</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(round.assessments).flatMap(([cat, list]) =>
                list.map((a, i) => (
                  <tr key={`${cat}-${i}`} className="border-t border-rule align-top">
                    <th scope="row" className="mono py-1 pr-4 text-left font-normal">{cat}</th>
                    <td className="mono py-1 pr-4">{a.probe}.{a.rule}</td>
                    <td className={`py-1 pr-4 ${a.outcome === "SUPPORTS" ? "text-ok" : a.outcome === "CONTRADICTS" ? "text-bad" : ""}`}>{a.outcome.toLowerCase()}</td>
                    <td className="py-1">{a.why}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </div>
    );
  }
  const c = data.candidates[round.candidate?.candidate === "v2fix" ? "v2fix" : "v1r"];
  if (id === "replay") {
    return (
      <div className={small}>
        <p>
          Candidate chosen: <span className="mono">{round.candidate?.candidate}</span> for broken release{" "}
          <span className="mono">{round.candidate?.broken}</span>. Recorded rationale: {round.candidate?.rationale}
        </p>
        <ul className="m-0 list-none p-0">
          {(["B", "C", "F"] as const).map((k) => (
            <li key={k} className="border-t border-rule py-1">
              <span className="mono">{k}</span> release <span className="mono">{c.arms[k].release}</span>: {c.arms[k].failed} of {c.arms[k].offered} failed,{" "}
              {c.arms[k].discrepancies} baskets differ, p95 {ms(c.arms[k].p95_us)}
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div className={small}>
      <p>
        Decision <b className={round.decision === "REFUSED" ? "text-bad" : "text-ok"}>{round.decision.replace("_", " ").toLowerCase()}</b>, reason{" "}
        <span className="mono">{round.reason}</span>
        {round.failedRules.length ? (
          <>
            , failed rule <span className="mono">{round.failedRules.join(", ")}</span>
          </>
        ) : (
          ", no rule failed"
        )}
        .
      </p>
    </div>
  );
}
