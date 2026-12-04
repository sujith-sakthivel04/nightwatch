import { MotionConfig } from "motion/react";
import { Apply } from "./components/Apply";
import { Console } from "./components/Console";
import { Explorer } from "./components/Explorer";
import Hero from "./components/Hero";
import { Hostile } from "./components/Hostile";
import { Limits } from "./components/Limits";
import { Nav, ScrollRuler } from "./components/Nav";
import { Pipeline } from "./components/Pipeline";
import { Postmortem } from "./components/Postmortem";
import { PrecisionCursor } from "./components/PrecisionCursor";
import { Statement } from "./components/Statement";
import { SmoothScroll } from "./lib/smooth-scroll";

export default function App() {
  return (
    // reducedMotion="user": transform and layout animations are switched off for people who ask for less motion.
    // Components with their own animation (canvas, clip-path, SVG paths, count-up) read the same preference themselves.
    <MotionConfig reducedMotion="user">
      <SmoothScroll>
      <PrecisionCursor />
      <a href="#main" className="absolute left-2 top-5 z-50 -translate-y-24 bg-ink px-3 py-2 text-paper focus:translate-y-0">
        Skip to content
      </a>
      <ScrollRuler />
      <Nav />
      <main id="main">
        <Hero />
        <Statement />
        <Pipeline />
        <Hostile />
        <Explorer />
        <Console />
        <Postmortem />
        <Apply />
        <Limits />
      </main>
      <footer className="frame py-10 text-sm text-ink-2">
        <p className="max-w-[70ch]">
          Code, tests, migrations and every benchmark row are in the repository. Credits: PostgreSQL, psycopg, Starlette, Uvicorn, Pydantic, PyYAML,
          pytest, ruff, mypy and Docker Compose for the system; React, Motion, GSAP, Tailwind CSS, Vite and TypeScript for this page. All data is
          synthetic.
        </p>
      </footer>
      </SmoothScroll>
    </MotionConfig>
  );
}
