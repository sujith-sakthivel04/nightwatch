import { useEffect, useState } from "react";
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

const SHIELD = "M48 5 L87 19 V52 C87 77 70 94 48 103 C26 94 9 77 9 52 V19 Z";

/**
 * The shield that appears when NightWatch withholds a hostile label. It draws itself, a dashed ring turns around it, and the
 * SHA-256 of the raw label (computed here, in the page) resolves character by character: the text is sealed, identified by
 * its hash, and never reaches the model. Decorative: the words beside it carry the meaning, and it is mounted fresh (keyed)
 * whenever the label changes.
 */
export function QuarantineShield({ raw, withheld }: { raw: string; withheld: boolean }) {
  const reduced = useReducedMotion();
  const hex = useSha256(raw);
  const t = (d: number, delay = 0) => (reduced ? { duration: 0 } : { duration: d, delay, ease: "easeOut" as const });
  return (
    <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
      <svg aria-hidden="true" viewBox="0 0 96 108" className="h-[88px] w-[78px] shrink-0 overflow-visible">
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
        <motion.path
          d={SHIELD}
          fill="var(--color-ok)"
          fillOpacity={0.1}
          stroke="var(--color-ok)"
          strokeWidth={2}
          strokeLinejoin="round"
          initial={{ pathLength: 0 }}
          animate={{ pathLength: 1 }}
          transition={t(0.9)}
        />
        {/* a padlock when the label is withheld, a bracket pair when it is only escaped */}
        {withheld ? (
          <>
            <motion.path d="M38 56 V47 a10 10 0 0 1 20 0 V56" fill="none" stroke="var(--color-ok)" strokeWidth={2.5} strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.5, 0.7)} />
            <motion.rect x="33" y="56" width="30" height="21" rx="2" fill="none" stroke="var(--color-ok)" strokeWidth={2.5} initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.6, 0.5)} />
            <motion.path d="M48 64 V70" stroke="var(--color-ok)" strokeWidth={2.5} strokeLinecap="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.3, 1.1)} />
          </>
        ) : (
          <>
            <motion.path d="M40 40 H34 V70 H40" fill="none" stroke="var(--color-ok)" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.5, 0.6)} />
            <motion.path d="M56 40 H62 V70 H56" fill="none" stroke="var(--color-ok)" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={t(0.5, 0.75)} />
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
