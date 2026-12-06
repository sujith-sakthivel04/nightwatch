import { useEffect, useReducer, useRef, useState } from "react";
import { LayoutGroup, motion, type Variants } from "motion/react";
import { useReducedMotion } from "../lib/hooks";
import data from "../data";
import { ENDED, SCENARIOS, nextActor, reduceApproval, type Role, type Stage } from "../lib/approval";
import { Path, Section } from "./Section";
import { Bento } from "./Bento";

const release = data.candidates.v2fix.arms.F.release;

const ROLES: { key: Role; title: string; id: string; text: string }[] = [
  { key: "agent", title: "Agent", id: "nw_agent", text: "Verifies by replay and records a receipt. Cannot approve and cannot apply." },
  { key: "operator", title: "Operator", id: "nw_operator", text: "Approves by presenting the receipt's digest. Cannot apply." },
  { key: "executor", title: "Executor", id: "nw_executor", text: "Applies the approved action to the target. Cannot approve." },
];

function log(stage: Stage): { text: string; kind: "pass" | "note" }[] {
  const lines: { text: string; kind: "pass" | "note" }[] = [
    { kind: "note", text: `Replay verified ${release}: VERIFIED_REPLAY, all checks closed. The receipt is recorded and expires after one hour.` },
  ];
  if (stage === "verified") return lines;
  lines.push({ kind: "pass", text: "The digest presented matches the receipt. Approval recorded for this receipt only." });
  if (stage === "approved") return lines;
  lines.push(
    { kind: "pass", text: "Target generation still matches what was verified (compare-and-swap)." },
    { kind: "pass", text: "Policy allows it: service on the allowlist, outside freeze windows, under the hourly limit." },
  );
  if (stage === "applied")
    lines.push({ kind: "pass", text: `Health check passed. Status APPLIED: the target moves to ${release} by compare-and-swap on its generation.` });
  if (stage === "reverted")
    lines.push({ kind: "note", text: "Health check failed. The executor deployed the previous release and confirmed it is running. Status REVERTED: the target did not move." });
  if (stage === "quarantined")
    lines.push({ kind: "note", text: "Health check failed and the previous release could not be proven running. Status QUARANTINED: the target blocks all new approvals until an operator resolves it." });
  return lines;
}

const TRIES = {
  agent: "Refused. The agent role has no permission to call the approval function. Separation of duty is enforced by database privileges, not by the Python code (tests/test_executor.py, test_viewers_agents_and_executors_cannot_approve).",
  digest: "Refused. An approval must present the receipt's digest, and a different value is rejected (tests/test_executor.py, test_approval_must_present_the_receipt_digest).",
} as const;

/** A plain button: the press and hover are the shared hardware micro-interactions in styles.css. */
function TapButton({ className = "", children, ...rest }: React.ComponentProps<"button">) {
  return (
    <button type="button" className={`btn ${className}`} {...rest}>
      {children}
    </button>
  );
}

/** A tick that draws itself. */
function Tick({ delay = 0, size = 16, tone = "ok" }: { delay?: number; size?: number; tone?: "ok" | "warn" }) {
  const reduced = useReducedMotion();
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 16 16" className="shrink-0 overflow-visible">
      <motion.path
        d={tone === "ok" ? "M2.5 8.5 L6.5 12 L13.5 3.5" : "M3 3 L13 13 M13 3 L3 13"}
        fill="none"
        stroke={tone === "ok" ? "var(--color-ok)" : "var(--color-warn)"}
        strokeWidth={2}
        strokeLinecap="round"
        strokeLinejoin="round"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={reduced ? { duration: 0 } : { duration: 0.45, delay, ease: "easeOut" }}
      />
    </svg>
  );
}

const rise: Variants = { hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0, transition: { type: "spring", stiffness: 260, damping: 28 } } };
const stagger: Variants = { hidden: {}, show: { transition: { staggerChildren: 0.12, delayChildren: 0.05 } } };

type Link = { label: string; on: boolean; bad?: boolean };

/**
 * The chain a verified fix goes through, drawn as it is completed: receipt, digest match, approval, execution. Each node
 * draws its tick as its stage is reached and the line between nodes draws toward it. The words under each node carry the
 * state; the drawing is decoration. The digest shown is the recorded digest of the frozen workload the replay ran.
 */
function Chain({ stage }: { stage: Stage }) {
  const reduced = useReducedMotion();
  const approved = stage !== "verified";
  const ended = ENDED(stage);
  const links: Link[] = [
    { label: "Receipt recorded", on: true },
    { label: "Digest matches", on: approved },
    { label: "Approved", on: approved },
    { label: stage === "applied" ? "Applied" : stage === "reverted" ? "Reverted" : stage === "quarantined" ? "Quarantined" : "Executed", on: ended, bad: stage === "reverted" || stage === "quarantined" },
  ];
  return (
    <div className="mt-8">
      <ol className="m-0 grid list-none grid-cols-4 gap-x-2 p-0">
        {links.map((l, i) => (
          <li key={l.label} className="min-w-0">
            <div className="flex items-center">
              <span className={`grid size-8 shrink-0 place-items-center rounded-full border ${l.on ? (l.bad ? "border-warn" : "border-ok") : "border-rule"}`}>
                {l.on ? <Tick tone={l.bad ? "warn" : "ok"} delay={reduced ? 0 : 0.15} /> : null}
              </span>
              {i < links.length - 1 ? (
                <svg aria-hidden="true" className="h-8 min-w-0 flex-1" viewBox="0 0 100 32" preserveAspectRatio="none">
                  <path d="M0 16 H100" stroke="var(--color-rule)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
                  <motion.path
                    d="M0 16 H100"
                    stroke="var(--color-ink)"
                    strokeWidth={1.5}
                    vectorEffect="non-scaling-stroke"
                    initial={false}
                    animate={{ pathLength: links[i + 1]?.on ? 1 : 0 }}
                    transition={reduced ? { duration: 0 } : { duration: 0.5, ease: "easeOut" }}
                  />
                </svg>
              ) : null}
            </div>
            <span className={`mt-1.5 block text-sm ${l.on ? (l.bad ? "text-warn" : "text-ink") : "text-ink-2"}`}>{l.label}</span>
          </li>
        ))}
      </ol>
      <p className="well m-0 mt-3 max-w-none px-3 py-2 text-sm text-ink-2">
        Recorded workload digest: <code>{data.candidates.v2fix.workloadDigest}</code>
      </p>
    </div>
  );
}

/** What a role's keycard is stamped with once its part is done, or null while it is still blank. Mirrors doneFor() in Apply. */
function stampFor(r: Role, stage: Stage): { text: string; tone: "ok" | "warn" } | null {
  if (r === "agent") return { text: "VERIFIED", tone: "ok" };
  if (r === "operator") return stage === "verified" ? null : { text: "APPROVED", tone: "ok" };
  if (!ENDED(stage)) return null;
  return stage === "applied" ? { text: "APPLIED", tone: "ok" } : stage === "reverted" ? { text: "REVERTED", tone: "warn" } : { text: "QUARANTINED", tone: "warn" };
}

/**
 * A physical keycard for one role. The card shows the role's database login; when the role's part is done a stamp comes down
 * on it (a spring: it lands a little large and rotated, settles, and the card gives under it). The words on the stamp repeat
 * what the heading and the chain already say, so the stamp is decoration and hidden from assistive technology. Under reduced
 * motion it simply appears.
 */
function Keycard({ id, stamp }: { id: string; stamp: { text: string; tone: "ok" | "warn" } | null }) {
  const reduced = useReducedMotion();
  const tone = stamp?.tone === "warn" ? "text-warn" : "text-ok";
  const tilt = useRef<HTMLDivElement>(null);
  // the card leans toward a mouse pointer over it (a 3D tilt written straight to the element, no state) and a glint follows the pointer
  const move = (e: React.PointerEvent) => {
    const el = tilt.current;
    if (!el || reduced || e.pointerType !== "mouse") return;
    const r = el.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width - 0.5;
    const py = (e.clientY - r.top) / r.height - 0.5;
    el.style.transform = `perspective(640px) rotateX(${(-py * 16).toFixed(2)}deg) rotateY(${(px * 20).toFixed(2)}deg)`;
    el.style.setProperty("--gx", `${((px + 0.5) * 100).toFixed(1)}%`);
    el.style.setProperty("--gy", `${((py + 0.5) * 100).toFixed(1)}%`);
  };
  const rest = () => {
    if (tilt.current) tilt.current.style.transform = "";
  };
  return (
    <div ref={tilt} className="keycard-tilt mt-5 max-w-[17rem]" onPointerMove={move} onPointerLeave={rest}>
    <motion.div
      key={stamp?.text ?? "blank"}
      aria-hidden="true"
      className="surface-chrome relative aspect-[1.586/1] overflow-hidden rounded-xl p-4"
      initial={{ y: 0, scale: 1 }}
      animate={stamp && !reduced ? { y: [0, 4, 0], scale: [1, 0.985, 1] } : { y: 0, scale: 1 }}
      transition={{ duration: 0.4, delay: 0.12, ease: "easeOut" }}
    >
      <span className="keycard-glint" />
      <div className="plate-chrome -mx-4 -mt-4 h-6 rounded-none border-x-0 border-t-0 py-0" />
      <code className="mt-3 block text-[0.8125rem] tracking-[0.04em]">{id}</code>
      <span className="mt-1 block text-[0.6875rem] uppercase tracking-[0.18em] text-ink-2">NightWatch role</span>
      {/* the key switch: a keycap that sits down when the card has been used */}
      <span className={`keycap absolute bottom-4 left-4 ${stamp ? "keycap-down" : ""}`} />
      {stamp ? (
        <motion.span
          className={`absolute bottom-3 right-3 rounded-[3px] border-2 px-2.5 pb-0.5 pt-1 text-[0.9375rem] font-semibold tracking-[0.1em] ${stamp.tone === "ok" ? "border-emerald-800 bg-gradient-to-b from-emerald-600 to-emerald-800 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_2px_6px_-2px_rgba(4,120,87,0.6)]" : `border-current ${tone}`}`}
          initial={reduced ? false : { scale: 1.9, opacity: 0, rotate: -16, y: -26 }}
          animate={{ scale: 1, opacity: 1, rotate: -6, y: 0 }}
          transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 520, damping: 21, mass: 0.8 }}
        >
          {stamp.text}
        </motion.span>
      ) : null}
    </motion.div>
    </div>
  );
}

/**
 * A mechanical latch under a keycard. It is the same control as the matching button below, made physical: the handle slides home
 * with a short overshoot when the role's part is done. The agent's latch refuses (it slides part way, hits the stop and springs
 * back), because the agent cannot approve. Disabled when it is not that role's turn.
 */
function Latch({ on, can, deny, label, children, onPress }: { on: boolean; can: boolean; deny: boolean; label: string; children: string; onPress: () => void }) {
  return (
    <button type="button" className="latch mt-3" data-on={on || undefined} data-deny={deny || undefined} disabled={!can} aria-label={label} onClick={onPress}>
      <span className="latch-track" aria-hidden="true">
        <span className="latch-handle" />
      </span>
      <span className="latch-label">{children}</span>
    </button>
  );
}

/** The approval walkthrough. A labelled walkthrough, not a live system: the runtime the executor applies to is simulated. */
export function Apply() {
  const [stage, dispatch] = useReducer(reduceApproval, "verified" as Stage);
  const [tried, setTried] = useState<keyof typeof TRIES | null>(null);
  const who = nextActor(stage);
  const ended = ENDED(stage);

  const [denied, setDenied] = useState(false);
  const denyTimer = useRef(0);
  useEffect(() => () => window.clearTimeout(denyTimer.current), []);
  const press = (r: Role) => {
    if (r === "agent") {
      setTried("agent");
      setDenied(true);
      window.clearTimeout(denyTimer.current);
      denyTimer.current = window.setTimeout(() => setDenied(false), 520);
    } else if (r === "operator") {
      setTried(null);
      dispatch({ type: "approve" });
    } else {
      dispatch({ type: "execute", scenario: SCENARIOS[0]!.key });
    }
  };
  const canPress = (r: Role) => (r === "agent" ? stage === "verified" : r === "operator" ? stage === "verified" : stage === "approved");
  const latchLabel = (r: Role) =>
    r === "agent" ? "Latch the agent card: try approving as the agent (it is refused)" : r === "operator" ? "Latch the operator card: approve with the receipt digest" : "Latch the executor card: execute on the simulated runtime";

  const doneFor = (r: Role) => (r === "agent" ? true : r === "operator" ? stage !== "verified" : ended);

  return (
    <Section
      id="apply"
      title="A verified fix still needs a person."
      note={
        <>
          <p>
            A walkthrough, not a live system. The executor applies to a simulated runtime (<Path>InMemoryRuntime</Path>); nobody has applied a
            release to a real cluster with it.
          </p>
          <p>
            Roles, digest check, generation check, policy and rollback are tested in <Path>tests/test_executor.py</Path>. The demo shares one
            database password across roles: privilege separation, not credential separation (<Path>docs/THREAT_MODEL.md</Path>).
          </p>
        </>
      }
    >
      <p>Three roles, enforced by database privileges. Whoever verifies cannot approve, and whoever applies cannot approve either. Step through it on a simulated runtime.</p>

      <LayoutGroup id="apply-actor">
        <motion.ol className="m-0 mt-8 grid list-none gap-6 p-0 md:grid-cols-3" variants={stagger} initial="hidden" whileInView="show" viewport={{ once: true, margin: "0px 0px -12% 0px" }}>
          {ROLES.map((r) => {
            const here = r.key === who;
            const done = doneFor(r.key);
            const stamp = stampFor(r.key, stage);
            return (
              <Bento as="li" key={r.key} variants={rise} tilt={7} className="p-6">
                {here ? <motion.span layoutId="actor-mark" aria-hidden="true" className="absolute right-6 top-6 size-[11px] bg-ink" transition={{ type: "spring", stiffness: 420, damping: 34 }} /> : null}
                <h3 className="flex items-baseline gap-3 text-[1.75rem] font-light tracking-[-0.03em]">
                  {r.title}
                  <span className="text-sm font-normal text-ink-2">{here && !ended ? "next" : done ? "done" : ""}</span>
                </h3>
                <p className="m-0 mt-1 text-[1rem] text-ink-2">{r.text}</p>
                <Keycard id={r.id} stamp={stamp} />
                <Latch on={done && r.key !== "agent"} can={canPress(r.key)} deny={r.key === "agent" && denied} label={latchLabel(r.key)} onPress={() => press(r.key)}>
                  {r.key === "agent" ? "Try to approve" : r.key === "operator" ? "Approve" : "Execute"}
                </Latch>
              </Bento>
            );
          })}
        </motion.ol>
      </LayoutGroup>

      <Bento className="mt-6 p-6 md:p-8">
      <Chain stage={stage} />

      <div className="mt-6 flex flex-wrap gap-2.5">
        {stage === "verified" ? (
          <>
            <TapButton className="btn-solid" onClick={() => { setTried(null); dispatch({ type: "approve" }); }}>
              Approve with the receipt digest
            </TapButton>
            <TapButton onClick={() => setTried("agent")}>
              Try approving as the agent
            </TapButton>
            <TapButton onClick={() => setTried("digest")}>
              Try approving with a wrong digest
            </TapButton>
          </>
        ) : null}
        {stage === "approved"
          ? SCENARIOS.map((sc, i) => (
              <TapButton key={sc.key} className={i === 0 ? "btn-solid" : ""} onClick={() => dispatch({ type: "execute", scenario: sc.key })}>
                {i === 0 ? "Execute on the simulated runtime: " : "Simulate: "}
                {sc.label.toLowerCase()}
              </TapButton>
            ))
          : null}
        {stage !== "verified" ? (
          <TapButton onClick={() => { setTried(null); dispatch({ type: "reset" }); }}>
            Start over
          </TapButton>
        ) : null}
      </div>

      <div role="status" aria-live="polite" className="min-h-[3.5rem]">
        {tried && stage === "verified" ? <p className="mt-4 max-w-[62ch] border-l-2 border-bad pl-3 text-[1rem]">{TRIES[tried]}</p> : null}
      </div>

      <ul className="mt-2 max-w-[62ch] list-none p-0">
        {log(stage).map((l, n) => (
          <motion.li
            key={l.text}
            className="flex gap-3 border-t border-rule py-2 text-[1rem] last:border-b"
            initial={{ opacity: 0, y: 8 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ type: "spring", stiffness: 260, damping: 28, delay: n === 0 ? 0 : 0.08 }}
          >
            <span className={`flex w-14 shrink-0 items-start gap-1.5 text-sm ${l.kind === "pass" ? "text-ok" : "text-ink-2"}`}>
              {l.kind === "pass" ? <span className="mt-[3px]"><Tick size={14} delay={0.2} /></span> : null}
              {l.kind === "pass" ? "pass" : "note"}
            </span>
            <span>{l.text}</span>
          </motion.li>
        ))}
      </ul>
      <p className="mb-0 mt-4 max-w-[62ch] text-sm text-ink-2">Execute changes an in-memory stand-in, as in the repository. It is not a real cluster.</p>
      </Bento>
    </Section>
  );
}
