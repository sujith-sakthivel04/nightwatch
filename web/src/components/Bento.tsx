import { useRef } from "react";
import { motion, useMotionValue, useSpring, type HTMLMotionProps } from "motion/react";
import { useMedia, useReducedMotion } from "../lib/hooks";

type Tag = "div" | "li" | "section";

/**
 * An elevated white card: 85% white over a blur, layered soft shadows, and a specular sheen that follows the cursor
 * (CSS variables written straight to the element, so moving the pointer re-renders nothing). With `tilt` > 0 the card also
 * turns toward the pointer in perspective (a spring, at most `tilt` degrees). Both effects need a fine pointer and motion
 * allowed; otherwise the card is a plain static surface. Keyboard focus never depends on either.
 */
export function Bento({
  as = "div",
  tilt = 0,
  className = "",
  children,
  ...rest
}: { as?: Tag; tilt?: number } & Omit<HTMLMotionProps<"div">, "ref" | "onPointerMove" | "onPointerLeave">) {
  const reduced = useReducedMotion();
  const fine = useMedia("(hover: hover) and (pointer: fine)");
  const live = fine && !reduced;
  const el = useRef<HTMLDivElement>(null);
  const rx = useMotionValue(0);
  const ry = useMotionValue(0);
  const srx = useSpring(rx, { stiffness: 220, damping: 20, mass: 0.6 });
  const sry = useSpring(ry, { stiffness: 220, damping: 20, mass: 0.6 });
  const Tagged = motion[as] as typeof motion.div;

  // Pointer events only record the position; one requestAnimationFrame per frame writes the CSS variables and the tilt.
  const raf = useRef(0);
  const at = useRef({ x: 0, y: 0, w: 1, h: 1 });
  const paint = () => {
    raf.current = 0;
    const n = el.current;
    if (!n) return;
    const { x, y, w, h } = at.current;
    n.style.setProperty("--mx", `${x}px`);
    n.style.setProperty("--my", `${y}px`);
    n.style.setProperty("--sheen", "1");
    if (tilt > 0) {
      ry.set((x / w - 0.5) * 2 * tilt);
      rx.set(-(y / h - 0.5) * 2 * tilt);
    }
  };
  const move = (e: React.PointerEvent<HTMLDivElement>) => {
    const n = el.current;
    if (!live || !n || e.pointerType === "touch") return;
    const r = n.getBoundingClientRect();
    at.current = { x: e.clientX - r.left, y: e.clientY - r.top, w: r.width, h: r.height };
    if (!raf.current) raf.current = requestAnimationFrame(paint);
  };
  const leave = () => {
    cancelAnimationFrame(raf.current);
    raf.current = 0;
    el.current?.style.setProperty("--sheen", "0");
    rx.set(0);
    ry.set(0);
  };

  return (
    <Tagged
      ref={el}
      className={`surface-ceramic ${live && tilt > 0 ? "bento-tilt" : ""} ${className}`}
      style={live && tilt > 0 ? { rotateX: srx, rotateY: sry, transformPerspective: 900 } : undefined}
      onPointerMove={move}
      onPointerLeave={leave}
      {...rest}
    >
      {children}
    </Tagged>
  );
}
