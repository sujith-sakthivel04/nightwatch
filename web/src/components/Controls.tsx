import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { LayoutGroup, motion } from "motion/react";
import { fmt, useReducedMotion } from "../lib/hooks";

export interface Option<T extends string> {
  value: T;
  label: ReactNode;
}

/**
 * One choice out of a few. Two looks, one behaviour: a radio group with a roving tab stop (arrow keys, Home, End).
 *  seg:   an outlined pill; the selected segment is a shared element that travels between segments.
 *  chips: separate chips for longer lists; the selected chip is solid and carries a tick.
 */
export function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
  variant = "seg",
}: {
  label: string;
  value: T;
  options: Option<T>[];
  onChange: (v: T) => void;
  variant?: "seg" | "chips";
}) {
  const gid = useId();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent, i: number) => {
    const n = options.length;
    const to =
      e.key === "ArrowRight" || e.key === "ArrowDown"
        ? (i + 1) % n
        : e.key === "ArrowLeft" || e.key === "ArrowUp"
          ? (i + n - 1) % n
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? n - 1
              : -1;
    if (to < 0) return;
    e.preventDefault();
    const o = options[to];
    if (!o) return;
    onChange(o.value);
    refs.current[to]?.focus();
  };

  const buttons = options.map((o, i) => {
    const on = o.value === value;
    return (
      <button
        key={o.value}
        ref={(el) => {
          refs.current[i] = el;
        }}
        type="button"
        role="radio"
        aria-checked={on}
        tabIndex={on ? 0 : -1}
        onClick={() => onChange(o.value)}
        onKeyDown={(e) => onKey(e, i)}
        className={variant === "seg" ? "seg-btn" : "chip chip-slide"}
      >
        {on ? (
          <motion.span
            layoutId={variant === "seg" ? "seg-pill" : "chip-pill"}
            className="absolute inset-0 rounded-full"
            style={{ background: "var(--ctl-on-bg, var(--color-ink))" }}
            transition={{ type: "spring", stiffness: 460, damping: 34 }}
          />
        ) : null}
        <span className="relative">{o.label}</span>
      </button>
    );
  });

  return (
    <LayoutGroup id={gid}>
      <div role="radiogroup" aria-label={label} className={variant === "seg" ? "seg surface-glass" : "flex flex-wrap gap-2"}>
        {buttons}
      </div>
    </LayoutGroup>
  );
}

/** An on/off choice as a chip. Pressed means included; the tick on the chip says so without colour. */
export function ToggleChip({ on, onChange, children }: { on: boolean; onChange: (next: boolean) => void; children: ReactNode }) {
  return (
    <button type="button" className="chip" aria-pressed={on} onClick={() => onChange(!on)}>
      {children}
    </button>
  );
}

/**
 * A number that counts to its value when the value changes. The real value is always in the text (screen readers and
 * reduced motion get it at once); the animated copy is decorative. It never animates on first paint.
 */
export function CountUp({ value, className }: { value: number; className?: string }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (reduced) {
      from.current = value;
      setShown(value);
      return;
    }
    const a = from.current;
    if (a === value) return;
    let raf = 0;
    let t0: number | null = null;
    const D = 700;
    const tick = (ts: number) => {
      t0 ??= ts;
      const k = Math.min(1, (ts - t0) / D);
      const v = Math.round(a + (value - a) * (1 - (1 - k) ** 3));
      from.current = v;
      setShown(v);
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, reduced]);
  return (
    <>
      <span className="sr-only">{fmt(value)}</span>
      <span aria-hidden="true" className={className}>
        {fmt(shown)}
      </span>
    </>
  );
}
