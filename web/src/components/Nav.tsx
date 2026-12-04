import { useEffect, useRef, useState } from "react";

export const SECTIONS: [string, string][] = [
  ["story", "Incident"],
  ["how", "Decisions"],
  ["poison", "Hostile input"],
  ["results", "Results"],
  ["console", "Console"],
  ["postmortem", "Postmortem"],
  ["apply", "Applying"],
  ["limits", "Limits"],
];

/**
 * The scroll ruler: a row of ticks along the top edge, a taller tick where each section starts, and a head that follows the
 * page scroll. It is the tick motif doing a real job (where am I on the page). Decorative for assistive technology: the page
 * itself already tells a screen reader where it is. Only transforms move.
 */
export function ScrollRuler() {
  const head = useRef<HTMLDivElement>(null);
  const line = useRef<HTMLDivElement>(null);
  const [marks, setMarks] = useState<number[]>([]);

  useEffect(() => {
    let raf = 0;
    let max = 1;
    const paint = () => {
      raf = 0;
      const p = Math.min(1, Math.max(0, window.scrollY / max));
      if (head.current) head.current.style.transform = `translateX(${p * (window.innerWidth - 2)}px)`;
      if (line.current) line.current.style.transform = `scaleX(${p})`;
    };
    const measure = () => {
      max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const next: number[] = [];
      for (const [id] of SECTIONS) {
        const el = document.getElementById(id);
        if (el) next.push(Math.min(1, Math.max(0, (el.getBoundingClientRect().top + window.scrollY) / max)));
      }
      setMarks(next);
      paint();
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(paint);
    };
    const ro = new ResizeObserver(measure);
    ro.observe(document.body);
    measure();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", measure);
    return () => {
      ro.disconnect();
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", measure);
    };
  }, []);

  return (
    <div className="ruler" aria-hidden="true">
      {marks.map((m, i) => (
        <i key={i} className="absolute bottom-0 block h-2.5 w-px bg-ink-2" style={{ left: `${m * 100}%` }} />
      ))}
      <div ref={line} className="absolute inset-x-0 bottom-0 h-px origin-left bg-ink" style={{ transform: "scaleX(0)" }} />
      <div ref={head} className="absolute bottom-0 left-0 h-3.5 w-0.5 bg-ink" />
    </div>
  );
}

export function Nav() {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver(
      (es) => {
        for (const e of es) if (e.isIntersecting) setActive(e.target.id);
      },
      { rootMargin: "-35% 0px -60% 0px" },
    );
    for (const [id] of SECTIONS) {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    }
    return () => io.disconnect();
  }, []);

  return (
    <div className="surface-glass z-30 rounded-none border-x-0 border-t-0 story:sticky story:top-[14px]">
      <nav aria-label="Sections" className="frame flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2">
        <a href="#top" className="text-[1.125rem] font-semibold no-underline">
          NightWatch
        </a>
        <ul className="m-0 flex list-none flex-wrap gap-x-1 gap-y-0.5 p-0">
          {SECTIONS.map(([id, label]) => (
            <li key={id}>
              <a
                href={`#${id}`}
                aria-current={active === id ? "true" : undefined}
                className="pill min-h-10 border-transparent px-3.5 text-[0.9375rem] hover:border-ink-2 aria-[current=true]:border-ink"
              >
                {label}
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
