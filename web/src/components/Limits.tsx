import { Path, Section } from "./Section";

// Condensed from the README sections "What is NOT built" and "Honest limits". Plain statements, no softening.
const LIMITS = [
  "The executor applies to a simulated runtime. InMemoryRuntime stands in for an orchestrator; there is no Kubernetes or cloud adapter. Nobody has applied a release to a real cluster with it.",
  "The console is a localhost tool: one shared bearer token, no accounts, no TLS, no audit beyond the operator id. It is not safe to expose to a network.",
  "Orchestration is in-process. The loop is resumable and fenced, but there is no job queue or multi-worker deployment.",
  "Diagnosis is narrow: four probes, and only a bad deploy has a remediation playbook. Config errors, slow dependencies and retry amplification are escalated.",
  "Replay compares releases of one service on a synthetic workload. The payment provider is not modelled, and stateful faults are out of scope.",
  "All data is synthetic. One author wrote every case and every system, and there is no external benchmark.",
  "Real-model runs are one sample per cell. They show what happened, not how often. The latency guardrail was loosened after seeing results.",
  "The false-accept experiment (0 in 26 replays of two bad candidates) repeats one seeded workload with failures far from the thresholds. It is not a false-accept rate, and it does not test borderline fixes.",
];

export function Limits() {
  return (
    <Section
      id="limits"
      tone="tinted"
      wide
      title="What this does not show."
      note={
        <p>
          From the README sections &ldquo;What is NOT built&rdquo; and &ldquo;Honest limits&rdquo;, and <Path>docs/THREAT_MODEL.md</Path>, which lists
          what each control does and does not cover.
        </p>
      }
    >
      <div className="surface-ceramic p-5 md:p-8">
      <ul className="hair m-0 grid list-none gap-x-14 p-0 story:grid-cols-2">
        {LIMITS.map((l) => (
          <li key={l} className="py-3.5">
            {l}
          </li>
        ))}
      </ul>
      </div>
    </Section>
  );
}
