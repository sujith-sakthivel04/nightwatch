import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import Lenis from "lenis";
import { useReducedMotion } from "./hooks";

const LenisContext = createContext<Lenis | null>(null);

/** The active Lenis instance, or null (reduced motion, or before mount). Native scrolling is the fallback. */
export const useLenis = () => useContext(LenisContext);

/**
 * Smooth scrolling for the whole page. Lenis drives the real window scroll (no transforms, no scroll lock), so sticky
 * stages, anchors and the hero's scroll-linked story keep working (they read window.scrollY).
 * People who ask for reduced motion get the browser's own scrolling.
 */
export function SmoothScroll({ children }: { children: ReactNode }) {
  const reduced = useReducedMotion();
  const [lenis, setLenis] = useState<Lenis | null>(null);

  useEffect(() => {
    if (reduced) return;
    const instance = new Lenis({ anchors: true, autoRaf: false });
    const onTick = (ms: number) => instance.raf(ms);
    let frame = requestAnimationFrame(function loop(ms) {
      onTick(ms);
      frame = requestAnimationFrame(loop);
    });
    setLenis(instance);
    return () => {
      cancelAnimationFrame(frame);
      instance.destroy();
      setLenis(null);
    };
  }, [reduced]);

  return <LenisContext.Provider value={lenis}>{children}</LenisContext.Provider>;
}
