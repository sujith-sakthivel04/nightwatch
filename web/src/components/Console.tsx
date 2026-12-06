import { useEffect, useState } from "react";
import { motion } from "motion/react";
import data from "../data";
import { useInView, useReducedMotion } from "../lib/hooks";
import { Path, Section } from "./Section";

// A file in public/, copied from docs/console.png by scripts/export-data.mjs. The single-file build swaps this literal for a
// data: URI (scripts/inline.mjs), so keep it a plain string literal.
const CONSOLE_SRC = "./console.png";

// Where each callout points, as a share of the screenshot (placed by hand against the real image, 1100 x 780).
const CALLOUTS = [
  { x: 15, y: 25.5, text: "Two incidents: one authorized, one refused." },
  { x: 42, y: 22, text: "The verifier's decision, with its receipt and digest." },
  { x: 48, y: 38.8, text: "Revoke, or execute. The button says simulated runtime." },
  { x: 44, y: 55, text: "The live timeline: observations, assessments, the chosen candidate." },
] as const;

const ALT =
  "Screenshot of the NightWatch operator console. A list of two incidents, one authorized and one refused. The selected incident shows a verifier decision of VERIFIED_REPLAY with its receipt and digest, a Revoke button, and an Execute button labelled simulated runtime. Below it, a live timeline of events 15 to 27.";

/**
 * A real screenshot in a hairline frame, with numbered callouts that appear once, in order, when it first comes into view.
 * With reduced motion they are simply there. The markers are decoration; the numbered list beside it carries the same text.
 */
export function Console() {
  const reduced = useReducedMotion();
  const [ref, inView] = useInView<HTMLElement>("-10% 0px");
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (inView) setSeen(true);
  }, [inView]);
  const show = seen || reduced;
  const { w, h } = data.consoleShot;

  return (
    <Section
      id="console"
      tone="tinted"
      wide
      title="What the operator sees."
      note={
        <>
          <p>
            A real screenshot, <Path>{String(data.sources.console)}</Path> ({w} by {h}), taken against the simulated runtime. Callout positions
            were placed by hand.
          </p>
        </>
      }
    >
      <div className="grid items-start gap-x-12 gap-y-8 story:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <figure ref={ref} className="surface-ceramic m-0 rounded-[24px] p-2.5">
          <div className="well-screen relative overflow-hidden rounded-[16px]">
          <img src={CONSOLE_SRC} width={w} height={h} alt={ALT} className="block h-auto w-full" />
          {CALLOUTS.map((c, i) => (
            <motion.span
              key={i}
              aria-hidden="true"
              className="surface-glass absolute grid size-7 place-items-center rounded-full text-sm font-semibold text-ink"
              style={{ left: `${c.x}%`, top: `${c.y}%`, translate: "-50% -50%" }}
              initial={false}
              animate={show ? { opacity: 1, scale: 1 } : { opacity: 0, scale: 0.8 }}
              transition={reduced ? { duration: 0 } : { duration: 0.3, ease: "easeOut", delay: i * 0.12 }}
            >
              {i + 1}
            </motion.span>
          ))}
          </div>
        </figure>

        <div>
          <p className="max-w-[40ch] text-[1.25rem] leading-snug">A verified fix waits here for a person. Nothing runs until they press Execute.</p>
          <ol className="m-0 mt-5 list-none p-0">
            {CALLOUTS.map((c, i) => (
              <motion.li
                key={i}
                className="grid grid-cols-[2rem_minmax(0,1fr)] border-t border-rule py-3 first:border-t-0 first:pt-0"
                initial={false}
                animate={show ? { opacity: 1, y: 0 } : { opacity: 0, y: 8 }}
                transition={reduced ? { duration: 0 } : { duration: 0.3, ease: "easeOut", delay: 0.1 + i * 0.12 }}
              >
                <b className="font-semibold">{i + 1}</b>
                <span>{c.text}</span>
              </motion.li>
            ))}
          </ol>
        </div>
      </div>
    </Section>
  );
}
