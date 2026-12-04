import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion, useMotionValue, useSpring } from "framer-motion";
import { useMedia } from "../lib/hooks";

/**
 * A quiet follower for fine pointers. A small ring tracks the mouse on a spring. Over an element that carries
 * data-cursor="LABEL" (or any plain button or link, which get a default label) it grows into a pill badge.
 * Decorative only: the native cursor stays, nothing here takes focus or pointer events, and it is not rendered for
 * touch or for people who ask for reduced motion.
 */
const INTERACTIVE = "a[href], button:not(:disabled), [role='radio'], [role='tab'], input[type='range'], summary";
const SPRING = { stiffness: 520, damping: 42, mass: 0.35 };

type Badge = { label: string; onInk: boolean };

function badgeFor(target: EventTarget | null): Badge | null {
  if (!(target instanceof Element)) return null;
  const el = target.closest<HTMLElement>("[data-cursor]") ?? target.closest<HTMLElement>(INTERACTIVE);
  if (!el) return null;
  const label = el.dataset.cursor ?? "OPEN";
  return { label, onInk: el.closest(".inked") !== null };
}

export function PrecisionCursor() {
  const fine = useMedia("(hover: hover) and (pointer: fine)");
  const reduced = useMedia("(prefers-reduced-motion: reduce)");
  const x = useMotionValue(-100);
  const y = useMotionValue(-100);
  const sx = useSpring(x, SPRING);
  const sy = useSpring(y, SPRING);
  const [badge, setBadge] = useState<Badge | null>(null);
  const [shown, setShown] = useState(false);
  // what the React state currently says, so a pointer move only touches state when something actually changed
  const badgeNow = useRef<Badge | null>(null);
  const shownNow = useRef(false);
  const active = fine && !reduced;

  useEffect(() => {
    if (!active) return;
    const move = (e: PointerEvent) => {
      x.set(e.clientX);
      y.set(e.clientY);
      if (!shownNow.current) {
        shownNow.current = true;
        setShown(true);
      }
      const next = badgeFor(e.target);
      const prev = badgeNow.current;
      if (prev?.label !== next?.label || prev?.onInk !== next?.onInk) {
        badgeNow.current = next;
        setBadge(next);
      }
    };
    const leave = () => {
      shownNow.current = false;
      setShown(false);
    };
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
    };
  }, [active, x, y]);

  if (!active) return null;
  const onInk = badge?.onInk ?? false;
  return (
    <motion.div aria-hidden="true" className="precision-cursor" style={{ x: sx, y: sy, opacity: shown ? 1 : 0 }}>
      {/* both marks are position:absolute, so no popLayout (it injects a <style> element, which the page's CSP blocks) */}
      <AnimatePresence initial={false}>
        {badge ? (
          <motion.span
            key="pill"
            className={`precision-pill ${onInk ? "precision-pill-ink" : ""}`}
            initial={{ opacity: 0, scale: 0.4 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.4 }}
            transition={{ type: "spring", stiffness: 520, damping: 34 }}
          >
            {badge.label}
          </motion.span>
        ) : (
          <motion.span
            key="ring"
            className="precision-ring"
            initial={{ opacity: 0, scale: 0.4 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.4 }}
            transition={{ type: "spring", stiffness: 520, damping: 34 }}
          />
        )}
      </AnimatePresence>
    </motion.div>
  );
}
