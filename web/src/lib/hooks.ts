import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import { OFFERED } from "../data";

/** Subscribes to a media query. */
export function useMedia(query: string): boolean {
  const subscribe = useCallback(
    (cb: () => void) => {
      const mq = window.matchMedia(query);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    [query],
  );
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(query).matches,
    () => false,
  );
}

export const useReducedMotion = () => useMedia("(prefers-reduced-motion: reduce)");

/** True while the element is within the viewport. Heavy parts start work only while this is true. */
export function useInView<T extends Element>(rootMargin = "0px"): [RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!("IntersectionObserver" in window)) {
      setInView(true);
      return;
    }
    const io = new IntersectionObserver((es) => setInView(es.some((e) => e.isIntersecting)), { rootMargin });
    io.observe(el);
    return () => io.disconnect();
  }, [rootMargin]);
  return [ref, inView];
}

/**
 * The replay position, 0..OFFERED. play() sweeps from the start in `duration` ms; under reduced motion it jumps
 * to the end state instead. Starting a new sweep cancels the one in flight.
 */
export function useSweep(reduced: boolean, initial = OFFERED, duration = 3800) {
  const [pos, setPosState] = useState(initial);
  const [playing, setPlaying] = useState(false);
  const raf = useRef(0);

  const stop = useCallback(() => {
    cancelAnimationFrame(raf.current);
    setPlaying(false);
  }, []);

  const setPos = useCallback(
    (p: number) => {
      stop();
      setPosState(Math.max(0, Math.min(OFFERED, Math.round(p))));
    },
    [stop],
  );

  const play = useCallback(() => {
    cancelAnimationFrame(raf.current);
    if (reduced) {
      setPlaying(false);
      setPosState(OFFERED);
      return;
    }
    setPlaying(true);
    setPosState(0);
    let t0: number | null = null;
    const tick = (ts: number) => {
      t0 ??= ts;
      const p = Math.min(OFFERED, Math.round(((ts - t0) / duration) * OFFERED));
      setPosState(p);
      if (p < OFFERED) raf.current = requestAnimationFrame(tick);
      else setPlaying(false);
    };
    raf.current = requestAnimationFrame(tick);
  }, [reduced, duration]);

  useEffect(() => () => cancelAnimationFrame(raf.current), []);
  return { pos, setPos, play, stop, playing };
}

/** Thousands separators and a fixed number of decimals, locale-aware. */
export const fmt = (n: number, digits = 0) => n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
export const ms = (us: number) => `${(us / 1000).toFixed(1)} ms`;
