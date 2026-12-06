import { MotionConfig } from "motion/react";
import { Ambient } from "./components/Ambient";
import { Apply } from "./components/Apply";
import { Console } from "./components/Console";
import { Explorer } from "./components/Explorer";
import Hero from "./components/Hero";
import { Hostile } from "./components/Hostile";
import { Limits } from "./components/Limits";
import { Footer } from "./components/Footer";
import { Nav } from "./components/Nav";
import { Pipeline } from "./components/Pipeline";
import { Postmortem } from "./components/Postmortem";
import { Statement } from "./components/Statement";
import { useGlassSheen } from "./lib/glass";
import { SmoothScroll } from "./lib/smooth-scroll";

export default function App() {
  useGlassSheen();
  return (
    // reducedMotion="user": transform and layout animations are switched off for people who ask for less motion.
    // Components with their own animation (canvas, clip-path, SVG paths, count-up) read the same preference themselves.
    <MotionConfig reducedMotion="user">
      <SmoothScroll>
      <a href="#main" className="absolute left-2 top-5 z-50 -translate-y-24 bg-ink px-3 py-2 text-paper focus:translate-y-0">
        Skip to content
      </a>
      <Ambient mode="pearl" />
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
      <Footer />
      </SmoothScroll>
    </MotionConfig>
  );
}
