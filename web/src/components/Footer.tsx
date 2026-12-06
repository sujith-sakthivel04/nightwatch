import { useEffect, useRef } from "react";
import { useLenis } from "../lib/smooth-scroll";
import { SECTIONS } from "./Nav";

/**
 * The footer as an editorial spec sheet over the page backdrop, in three columns: what NightWatch is and its two headline specs,
 * an index of the sections (a hairline draws under a link on hover, the page glides to the section and its heading marks itself
 * for a moment), and a back-to-top control with a live vertical scroll gauge, with the stack credits. Nothing here claims more
 * than the page does: the replay is recorded data, the runtime is simulated, and all data is synthetic.
 */
export function Footer() {
  const lenis = useLenis();
  const gauge = useRef<HTMLElement>(null);
  const btn = useRef<HTMLButtonElement>(null);

  // the gauge: one transform per frame
  useEffect(() => {
    let raf = 0;
    const paint = () => {
      raf = 0;
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      if (gauge.current) gauge.current.style.transform = `scaleY(${Math.min(1, Math.max(0, window.scrollY / max))})`;
    };
    const on = () => {
      if (!raf) raf = requestAnimationFrame(paint);
    };
    paint();
    window.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", on);
      window.removeEventListener("resize", on);
    };
  }, []);

  // the magnetic pull: the button drifts a few pixels toward a fine pointer near it (individual `translate`, no state)
  useEffect(() => {
    const el = btn.current;
    if (!el || !window.matchMedia("(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)").matches) return;
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      const dx = e.clientX - (r.left + r.width / 2);
      const dy = e.clientY - (r.top + r.height / 2);
      const d = Math.hypot(dx, dy);
      el.style.translate = d < 90 ? `${(dx * 0.12).toFixed(1)}px ${(dy * 0.12).toFixed(1)}px` : "";
    };
    const leave = () => {
      el.style.translate = "";
    };
    window.addEventListener("pointermove", move, { passive: true });
    el.addEventListener("pointerleave", leave);
    return () => {
      window.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
    };
  }, []);

  const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const toTop = () => {
    if (lenis) lenis.scrollTo(0, { duration: 1.6, easing: (t: number) => 1 - Math.pow(1 - t, 3) });
    else window.scrollTo({ top: 0, behavior: calm() ? "auto" : "smooth" });
  };
  const toSection = (id: string) => (e: React.MouseEvent) => {
    const el = document.getElementById(id);
    if (!el) return;
    e.preventDefault();
    if (lenis) lenis.scrollTo(el, { offset: -88, duration: 1.4 });
    else el.scrollIntoView({ behavior: calm() ? "auto" : "smooth" });
    history.replaceState(null, "", `#${id}`);
    el.classList.remove("section-marked");
    void el.offsetWidth; // restart the mark if it is clicked twice
    el.classList.add("section-marked");
    window.setTimeout(() => el.classList.remove("section-marked"), 1500);
  };

  return (
    <footer className="frame pb-12 pt-10">
      <div className="surface-glass glass-live rounded-[24px] p-6 md:p-9">
      <div className="grid gap-x-12 gap-y-10 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <div>
          <p className="spec-engrave m-0 max-w-none">NIGHTWATCH // VERIFIED-FIX REPLAY</p>
          <p className="m-0 mt-4 max-w-[40ch] text-[0.9375rem] leading-snug">
            Deterministic pre-deploy incident replay. A proposed fix runs against the same traffic that broke production, every charge is
            checked against a ledger, and a person approves the release through a gated step. Verifying never applies anything.
          </p>
          <p className="m-0 mt-5 flex max-w-none flex-wrap gap-2">
            <span className="spec-pill">600-REQ REPLAY</span>
            <span className="spec-pill">DETERMINISTIC LEDGER VERIFIER</span>
          </p>
          <p className="m-0 mt-4 flex max-w-none flex-wrap items-center gap-x-2 gap-y-2 text-[0.8125rem] text-ink-2">
            <span className="kbd">←</span>
            <span className="kbd">→</span> Inspect <span aria-hidden="true">•</span> <span className="kbd">Esc</span> Unpin
          </p>
        </div>

        <nav aria-label="Section index">
          <p className="spec-engrave m-0 max-w-none">Index</p>
          <ul className="m-0 mt-3 grid list-none grid-cols-2 gap-x-6 p-0">
            {SECTIONS.map(([id, label], i) => (
              <li key={id}>
                <a href={`#${id}`} className="index-link" onClick={toSection(id)}>
                  <span className="mr-2 font-mono text-[0.6875rem] text-ink-2">{String(i + 1).padStart(2, "0")}</span>
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex flex-col justify-between gap-8">
          <div className="flex items-end gap-4">
            <span className="top-gauge" aria-hidden="true">
              <i ref={gauge} style={{ transform: "scaleY(0)" }} />
            </span>
            <button ref={btn} type="button" className="btn top-btn" onClick={toTop}>
              Back to top <span className="arrow" aria-hidden="true">↑</span>
            </button>
          </div>
          <p className="m-0 max-w-[44ch] text-[0.8125rem] leading-snug text-ink-2">
            Code, tests, migrations and every benchmark row are in the repository. Credits: PostgreSQL, psycopg, Starlette, Uvicorn, Pydantic,
            PyYAML, pytest, ruff, mypy and Docker Compose for the system; React, Motion, Lenis, Tailwind CSS, Vite and TypeScript for this page.
            All data is synthetic.
          </p>
        </div>
      </div>
      </div>
    </footer>
  );
}
