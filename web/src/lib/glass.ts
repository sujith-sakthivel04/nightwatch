import { useEffect } from "react";
import { useReducedMotion } from "./hooks";

/**
 * One pointer listener for every glass surface on the page. It finds the glass element under the pointer (and the one around
 * it, if any), and once per animation frame writes --mx and --my (the pointer position inside it) and --sheen (1) so the CSS can
 * draw a specular highlight that follows the cursor. Leaving a surface sets --sheen back to 0. No React state, no per-card
 * listeners. Fine pointers and allowed motion only; otherwise the surfaces are plain glass.
 */
const SEL = ".surface-ceramic, .bento, .glass-live, .well";

export function useGlassSheen() {
  const reduced = useReducedMotion();
  useEffect(() => {
    if (reduced || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    let raf = 0;
    let x = 0;
    let y = 0;
    let target: Element | null = null;
    let lit: HTMLElement[] = [];
    const paint = () => {
      raf = 0;
      const inner = target?.closest<HTMLElement>(SEL) ?? null;
      const outer = inner?.parentElement?.closest<HTMLElement>(SEL) ?? null;
      const next = [inner, outer].filter((n): n is HTMLElement => n !== null);
      for (const n of lit) if (!next.includes(n)) n.style.setProperty("--sheen", "0");
      for (const n of next) {
        const r = n.getBoundingClientRect();
        n.style.setProperty("--mx", `${(x - r.left).toFixed(0)}px`);
        n.style.setProperty("--my", `${(y - r.top).toFixed(0)}px`);
        n.style.setProperty("--sheen", "1");
      }
      lit = next;
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType === "touch") return;
      x = e.clientX;
      y = e.clientY;
      target = e.target instanceof Element ? e.target : null;
      if (!raf) raf = requestAnimationFrame(paint);
    };
    const leave = () => {
      target = null;
      if (!raf) raf = requestAnimationFrame(paint);
    };
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      for (const n of lit) n.style.setProperty("--sheen", "0");
    };
  }, [reduced]);
}
