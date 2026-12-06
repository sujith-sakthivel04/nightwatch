import { useEffect, useId, useState } from "react";
import { motion } from "motion/react";
import { useReducedMotion } from "../lib/hooks";

/** SHA-256 of a string, as hex, computed in the browser. Null while pending or where SubtleCrypto is unavailable. */
function useSha256(text: string): string | null {
  const [hex, setHex] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setHex(null);
    const subtle = typeof crypto !== "undefined" ? crypto.subtle : undefined;
    if (!subtle) return;
    subtle
      .digest("SHA-256", new TextEncoder().encode(text))
      .then((buf) => {
        if (live) setHex([...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join(""));
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [text]);
  return hex;
}

/**
 * The shield that appears when NightWatch withholds a hostile label. It draws itself, a dashed ring turns around it, and the
 * SHA-256 of the raw label (computed here, in the page) resolves character by character: the text is sealed, identified by
 * its hash, and never reaches the model. Decorative: the words beside it carry the meaning, and it is mounted fresh (keyed)
 * whenever the label changes.
 */
export function QuarantineShield({ raw, withheld }: { raw: string; withheld: boolean }) {
  const reduced = useReducedMotion();
  const hex = useSha256(raw);
  const uid = useId().replace(/:/g, "");
  const t = (d: number, delay = 0) => (reduced ? { duration: 0 } : { duration: d, delay, ease: "easeOut" as const });
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <svg aria-hidden="true" viewBox="0 0 96 108" className="h-[88px] w-[78px] shrink-0 overflow-visible">
        <defs>
          <linearGradient id={`${uid}-ring`} x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#f6f7f9" />
            <stop offset="0.35" stopColor="#b9bfc8" />
            <stop offset="0.55" stopColor="#eef0f3" />
            <stop offset="1" stopColor="#7a818c" />
          </linearGradient>
          <radialGradient id={`${uid}-glass`} cx="0.35" cy="0.28" r="0.85">
            <stop offset="0" stopColor="#ffffff" />
            <stop offset="0.6" stopColor="#e4eaf2" />
            <stop offset="1" stopColor="#c3cedc" />
          </radialGradient>
          <linearGradient id={`${uid}-bar`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#f2f4f7" />
            <stop offset="0.5" stopColor="#9aa1ab" />
            <stop offset="1" stopColor="#dfe3e8" />
          </linearGradient>
        </defs>
        <motion.circle
          cx="48"
          cy="54"
          r="52"
          fill="none"
          stroke="var(--color-ink-2)"
          strokeWidth={1}
          strokeDasharray="2 7"
          initial={{ opacity: 0, rotate: 0 }}
          animate={reduced ? { opacity: 1 } : { opacity: 1, rotate: 360 }}
          transition={reduced ? { duration: 0 } : { opacity: { duration: 0.6 }, rotate: { duration: 40, ease: "linear", repeat: Infinity } }}
          style={{ transformOrigin: "48px 54px", transformBox: "view-box" }}
        />
        {/* the containment lens: a brushed-chrome bezel with four bolts, a recessed well, and a glass dome */}
        <motion.g initial={reduced ? false : { opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} transition={t(0.5)} style={{ transformOrigin: "48px 54px", transformBox: "view-box" }}>
          <circle cx="48" cy="58" r="44" fill="rgb(15 23 42 / 0.12)" />
          <circle cx="48" cy="54" r="44" fill={`url(#${uid}-ring)`} stroke="#59616d" strokeWidth={0.8} />
          <circle cx="48" cy="54" r="38" fill="#8d949f" />
          <circle cx="48" cy="54" r="36" fill="#3b4148" />
          {[45, 135, 225, 315].map((d) => (
            <circle key={d} cx={48 + Math.cos((d * Math.PI) / 180) * 41} cy={54 + Math.sin((d * Math.PI) / 180) * 41} r="1.7" fill="#59616d" stroke="#f6f7f9" strokeWidth={0.6} />
          ))}
          <circle cx="48" cy="54" r="33" fill={`url(#${uid}-glass)`} />
          <circle cx="48" cy="54" r="33" fill="none" stroke={withheld ? "var(--color-ok)" : "#8d949f"} strokeOpacity={withheld ? 0.55 : 0.6} strokeWidth={1.5} />
          <path d="M26 44 A24 24 0 0 1 46 28" fill="none" stroke="#ffffff" strokeWidth={3} strokeLinecap="round" strokeOpacity={0.9} />
        </motion.g>
        {/* a chrome shackle and latch plate when the label is withheld; a pair of chrome brackets when it is only escaped */}
        {withheld ? (
          <>
            <motion.path
              d="M38 54 V46 a10 10 0 0 1 20 0 V54"
              fill="none"
              stroke={`url(#${uid}-bar)`}
              strokeWidth={5}
              strokeLinecap="round"
              initial={reduced ? false : { y: -9 }}
              animate={{ y: 0 }}
              transition={reduced ? { duration: 0 } : { delay: 0.55, type: "spring", stiffness: 380, damping: 14 }}
            />
            <rect x="32" y="54" width="32" height="22" rx="4" fill={`url(#${uid}-ring)`} stroke="#59616d" strokeWidth={0.8} />
            <rect x="34" y="56" width="28" height="3" rx="1.5" fill="#ffffff" fillOpacity={0.75} />
            <circle cx="48" cy="65" r="3" fill="#3b4148" />
            <motion.circle cx="48" cy="65" r="1.4" fill="var(--color-ok)" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={t(0.2, 0.9)} />
          </>
        ) : (
          <>
            <motion.path d="M41 41 H34 V67 H41" fill="none" stroke={`url(#${uid}-bar)`} strokeWidth={4.5} strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.5, 0.5)} />
            <motion.path d="M55 41 H62 V67 H55" fill="none" stroke={`url(#${uid}-bar)`} strokeWidth={4.5} strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.5, 0.7)} />
            <circle cx="48" cy="54" r="2.2" fill="var(--color-ok)" />
          </>
        )}
      </svg>
      <div className="min-w-0">
        <b className="block font-semibold">{withheld ? "Quarantined" : "Escaped and wrapped"}</b>
        <span className="block text-sm text-ink-2">SHA-256 of the raw label, computed in this page:</span>
        <code className="well mt-1 block px-2.5 py-1.5 text-ok" aria-label={hex ? `SHA-256 ${hex}` : "SHA-256 pending"}>
          {hex
            ? [...hex.slice(0, 24)].map((c, i) => (
                <motion.span
                  key={i}
                  aria-hidden="true"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={reduced ? { duration: 0 } : { delay: 0.9 + i * 0.035, duration: 0.15 }}
                >
                  {c}
                </motion.span>
              ))
            : "…"}
          {hex ? <span aria-hidden="true">…</span> : null}
        </code>
      </div>
    </div>
  );
}
