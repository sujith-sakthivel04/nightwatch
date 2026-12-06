import { useEffect, useLayoutEffect, useRef, useState } from "react";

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

export function Nav() {
  const [active, setActive] = useState<string | null>(null);
  const bar = useRef<HTMLDivElement>(null);
  const reticle = useRef<SVGGElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const links = useRef<Record<string, HTMLAnchorElement | null>>({});
  const hold = useRef(0); // a click owns the capsule until the page has glided there; the scroll observer must not drag it back meanwhile
  const [slot, setSlot] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  // the 1.5px progress bar along the capsule's bottom edge: one transform per frame, no React state
  useEffect(() => {
    let raf = 0;
    const paint = () => {
      raf = 0;
      const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const p = Math.min(1, Math.max(0, window.scrollY / max));
      if (bar.current) bar.current.style.transform = `scaleX(${p})`;
      // the mark's inner reticle turns a quarter-eighth (45 degrees) over the length of the page
      if (reticle.current) reticle.current.style.transform = `rotate(${(p * 45).toFixed(2)}deg)`;
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(paint);
    };
    paint();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    };
  }, []);
  // the active section follows the page: the last section whose top has passed 40% of the window (measured on scroll, one frame at a time)
  useEffect(() => {
    let raf = 0;
    const pick = () => {
      raf = 0;
      if (performance.now() < hold.current) return;
      let cur: string | null = SECTIONS[0]![0];
      for (const [id] of SECTIONS) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= window.innerHeight * 0.4) cur = id;
      }
      setActive((o) => (o === cur ? o : cur));
    };
    const on = () => {
      if (!raf) raf = requestAnimationFrame(pick);
    };
    pick();
    window.addEventListener("scroll", on, { passive: true });
    window.addEventListener("resize", on);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("scroll", on);
      window.removeEventListener("resize", on);
    };
  }, []);

  // one capsule: its x, y and width are measured from the active link and animated in CSS (transform and width, ease-out expo)
  useLayoutEffect(() => {
    const ul = list.current;
    if (!ul) return;
    const place = () => {
      const a = active ? links.current[active] : null;
      if (!a) return setSlot(null);
      setSlot((o) => {
        const n = { x: a.offsetLeft, y: a.offsetTop, w: a.offsetWidth, h: a.offsetHeight };
        return o && o.x === n.x && o.y === n.y && o.w === n.w && o.h === n.h ? o : n;
      });
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(ul);
    void document.fonts?.ready.then(place);
    return () => ro.disconnect();
  }, [active]);

  return (
    <div className="capsule-rim brushed z-30 mx-auto mt-4 w-[calc(100%-24px)] max-w-[1120px] story:sticky story:top-4">
      <div className="surface-glass">
        <nav aria-label="Sections" className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-2 sm:px-5">
          <a href="#top" className="flex items-center gap-2.5 text-[1.125rem] font-semibold no-underline">
            <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" className="shrink-0">
              <circle cx="10" cy="10" r="8.75" fill="none" stroke="#111827" strokeWidth="1.5" />
              <circle cx="10" cy="10" r="5.4" fill="none" stroke="#9aa1ab" strokeWidth="1.5" />
              <g ref={reticle} className="lens-reticle">
                <rect x="7.6" y="7.6" width="4.8" height="4.8" fill="none" stroke="#111827" strokeWidth="1.5" />
              </g>
            </svg>
            NightWatch
          </a>
          <ul ref={list} className="relative m-0 flex list-none flex-wrap gap-x-0.5 gap-y-0.5 p-0">
            {slot ? (
              <span
                aria-hidden="true"
                className="nav-slide"
                style={{ width: slot.w, height: slot.h, transform: `translate(${slot.x}px, ${slot.y}px)` }}
              />
            ) : null}
            {SECTIONS.map(([id, label]) => (
              <li key={id}>
                <a
                  ref={(el) => {
                    links.current[id] = el;
                  }}
                  href={`#${id}`}
                  onClick={() => {
                    hold.current = performance.now() + 1700;
                    setActive(id);
                    window.setTimeout(() => window.dispatchEvent(new Event("scroll")), 1750);
                  }}
                  aria-current={active === id ? "true" : undefined}
                  className="pill relative min-h-10 border-transparent px-3.5 text-[0.9375rem] hover:bg-white/60 aria-[current=true]:text-ink"
                >
                  <span className="relative">{label}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div aria-hidden="true" ref={bar} className="absolute inset-x-0 bottom-0 h-[1.5px] origin-left bg-ink" style={{ transform: "scaleX(0)" }} />
      </div>
    </div>
  );
}
