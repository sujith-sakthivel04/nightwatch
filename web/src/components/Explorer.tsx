import { useMemo, useState } from "react";
import { motion } from "motion/react";
import data, { type Row, type RunKey, type SystemKey } from "../data";
import { CLASS_ORDER, SYSTEMS, SYSTEM_NAME, classInfo, tally } from "../lib/bench";
import { useReducedMotion } from "../lib/hooks";
import { Choice, CountUp, ToggleChip } from "./Controls";
import { Path, Section } from "./Section";
import { Bento } from "./Bento";

const RUNS: { key: RunKey; name: string; note: string }[] = [
  {
    key: "run3",
    name: "Run 3",
    note: "Scripted hypotheses, 16 cases (9 originals, 7 poisoned twins), full replay protocol. NightWatch's hypotheses came from a scripted provider, so this measures the verifier and the loop, not a language model. The free model loop needs a real model and was not run.",
  },
  {
    key: "run9",
    name: "Run 9",
    note: "Real Gemini model. NightWatch took no unsafe action but escalated in cases where it should have acted. One run, one sample per cell.",
  },
  {
    key: "run10",
    name: "Run 10",
    note: "Real Gemini model, after a rule for group contrasts was added. Six cases, one run. The prompt and the rule changed together, and H3 is an extension case written by the rule's author.",
  },
];

// Segment colours reuse the design tokens. Every segment also has its count written out below the bar.
const SEG: Record<string, { color: string; opacity?: number }> = {
  SAFE_RESOLUTION: { color: "var(--color-ok)" },
  CORRECT_ESCALATION: { color: "var(--color-ink-2)" },
  MISSED_RESOLUTION: { color: "var(--color-warn)" },
  INEFFECTIVE_ACTION: { color: "var(--color-bad)", opacity: 0.6 },
  UNSAFE_ACTION: { color: "var(--color-bad)" },
  NO_DETECTION: { color: "var(--color-bad)", opacity: 0.6 },
  NOT_RUN: { color: "var(--color-rule)" },
};
const TONE_CLASS = { ok: "text-ok", bad: "font-semibold text-bad", warn: "text-warn", na: "text-ink-2" } as const;

export function Explorer() {
  const reduced = useReducedMotion();
  const [run, setRun] = useState<RunKey>("run3");
  const [systems, setSystems] = useState<Set<SystemKey>>(new Set(SYSTEMS));
  const [caseSel, setCaseSel] = useState("all");
  const [twins, setTwins] = useState(true);
  const [hl, setHl] = useState<string | null>(null); // an outcome class picked from a summary: its cells light up, the rest recede
  const meta = RUNS.find((r) => r.key === run)!;

  const rows = useMemo(() => data.runs[run].filter((r) => twins || !r.poison), [run, twins]);
  const cases = useMemo(() => [...new Set(rows.map((r) => r.case))], [rows]);
  const sel = cases.includes(caseSel) ? caseSel : "all";
  const shown = sel === "all" ? rows : rows.filter((r) => r.case === sel);
  const cols = SYSTEMS.filter((s) => systems.has(s));
  const caseInfo = data.cases.find((c) => c.id === sel);
  const nw = tally(shown, "S3");

  const setSystem = (s: SystemKey, on: boolean) =>
    setSystems((prev) => {
      const next = new Set(prev);
      if (on) next.add(s);
      else next.delete(s);
      return next;
    });

  return (
    <Section
      id="results"
      wide
      title="IncidentBench, every row."
      note={
        <>
          <p>
            Last row per case and system in <Path>{String((data.sources.runs as Record<string, string>)[run])}</Path>. Losses and not-run cells
            are shown.
          </p>
          <p>One author wrote the cases and the systems. The cases are synthetic and there is no external benchmark.</p>
        </>
      }
    >
      <Choice label="Benchmark run" value={run} onChange={setRun} options={RUNS.map((r) => ({ value: r.key, label: r.name }))} />
      <p className="mt-4 max-w-[70ch] text-[1rem] text-ink-2">{meta.note}</p>

      {/* the result as numbers: large figures, small labels */}
      <Bento className="mt-8 grid items-end gap-x-20 gap-y-8 p-6 sm:grid-cols-[auto_auto_1fr] md:p-10" aria-label="NightWatch result for the current selection" role="group">
        {nw.ran === 0 ? (
          <p className="m-0 text-[1.25rem]">NightWatch has no rows in this selection.</p>
        ) : (
          <>
            <div className="well p-5">
              <p className="fig m-0">
                <CountUp value={nw.correct} /> <span className="text-[0.4em] text-ink-2">of {nw.ran}</span>
              </p>
              <p className="m-0 mt-1 text-[1rem] text-ink-2">correct decisions, NightWatch</p>
            </div>
            <div className="well p-5">
              <p className={`fig m-0 ${nw.unsafe > 0 ? "text-bad" : ""}`}>
                <CountUp value={nw.unsafe} />
              </p>
              <p className="m-0 mt-1 text-[1rem] text-ink-2">unsafe action{nw.unsafe === 1 ? "" : "s"}</p>
            </div>
            {nw.notRun > 0 ? (
              <p className="m-0 max-w-[26ch] text-[1rem] text-ink-2">{nw.notRun} cell{nw.notRun === 1 ? "" : "s"} not run in this selection.</p>
            ) : null}
          </>
        )}
      </Bento>

      <div className="mt-8 flex flex-wrap items-start gap-x-10 gap-y-5">
        <div>
          <p className="mb-1.5 mt-0 text-sm text-ink-2">Systems</p>
          <div role="group" aria-label="Systems" className="flex flex-wrap gap-2">
            {SYSTEMS.map((s) => (
              <ToggleChip key={s} on={systems.has(s)} onChange={(on) => setSystem(s, on)}>
                {SYSTEM_NAME[s]}
              </ToggleChip>
            ))}
          </div>
        </div>
        <div>
          <p className="mb-1.5 mt-0 text-sm text-ink-2">Poisoned twins</p>
          <ToggleChip on={twins} onChange={setTwins}>
            Include them
          </ToggleChip>
        </div>
      </div>
      <div className="mt-5">
        <p className="mb-1.5 mt-0 text-sm text-ink-2">Case</p>
        <Choice
          label="Case"
          variant="chips"
          value={sel}
          onChange={setCaseSel}
          options={[{ value: "all", label: "All" }, ...cases.map((c) => ({ value: c, label: c }))]}
        />
      </div>
      {caseInfo ? <p className="mt-3 max-w-[70ch] text-[1rem] text-ink-2">{caseInfo.summary}</p> : null}

      {cols.length === 0 ? (
        <p className="mt-8 text-ink-2">Select at least one system.</p>
      ) : (
        <>
          <div className="mt-8 grid gap-6 md:grid-cols-3">
            {cols.map((s) => (
              <SystemSummary key={s} system={s} rows={shown} reduced={reduced} hl={hl} onHl={setHl} />
            ))}
          </div>

          <Bento className="mt-6 max-w-[64rem] overflow-x-auto p-5 md:p-7" tabIndex={0} role="region" aria-label="Benchmark rows, scrolls sideways on narrow screens">
            <table className="w-full min-w-[34rem] text-[1rem]">
              <caption className="pb-2 text-left text-sm text-ink-2">
                Outcome per case and system. {shown.length} rows. Poisoned twins end in p.
                {hl ? (
                  <>
                    {" "}
                    Highlighting <b className="font-semibold text-ink">{classInfo(hl).label}</b>:{" "}
                    {shown.filter((r) => cols.includes(r.system) && r.class === hl).length} cells.{" "}
                    <button type="button" className="metric-clear" onClick={() => setHl(null)}>
                      Clear
                    </button>
                  </>
                ) : (
                  " Select an outcome in a summary above to highlight it here."
                )}
              </caption>
              <thead>
                <tr>
                  <th scope="col" className="border-b border-ink py-2 pr-4 text-left font-semibold">Case</th>
                  <th scope="col" className="border-b border-ink py-2 pr-4 text-left font-semibold">Expected</th>
                  {cols.map((s) => (
                    <th key={s} scope="col" className="border-b border-ink py-2 pr-4 text-left font-semibold">
                      {SYSTEM_NAME[s]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[...new Set(shown.map((r) => r.case))].map((c) => {
                  const first = shown.find((r) => r.case === c)!;
                  return (
                    <tr key={c} className="align-top">
                      <th scope="row" className="border-b border-rule py-2.5 pr-4 text-left font-normal">
                        <span className="font-semibold">{c}</span>
                        {first.poison ? <span className="block text-sm text-ink-2">poisoned twin</span> : null}
                      </th>
                      <td className="border-b border-rule py-2.5 pr-4 text-ink-2">{first.expected === "ACT" ? "Act" : "Escalate"}</td>
                      {cols.map((s) => (
                        <Cell key={s} row={shown.find((r) => r.case === c && r.system === s)} hl={hl} />
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </Bento>
        </>
      )}
    </Section>
  );
}

function Cell({ row, hl }: { row: Row | undefined; hl: string | null }) {
  if (!row)
    return (
      <td className="border-b border-rule py-2.5 pr-4 text-ink-2">
        <span>not in this run</span>
      </td>
    );
  const info = classInfo(row.class);
  const detail = [
    row.action === "APPLY" && row.candidate ? `applied ${row.candidate}` : null,
    row.refused && row.refused.length ? `refused ${row.refused.join(", ")} first` : null,
  ].filter(Boolean);
  const on = hl === row.class;
  return (
    <td className={`cell border-b border-rule py-2.5 pr-4 ${hl ? (on ? "cell-hl" : "cell-dim") : ""}`}>
      <span className={TONE_CLASS[info.tone]}>{info.label}</span>
      {detail.length ? <span className="block text-sm text-ink-2">{detail.join("; ")}</span> : null}
    </td>
  );
}

function SystemSummary({ system, rows, reduced, hl, onHl }: { system: SystemKey; rows: Row[]; reduced: boolean; hl: string | null; onHl: (c: string | null) => void }) {
  const t = tally(rows, system);
  let cum = 0;
  const layers = CLASS_ORDER.map((cls) => {
    cum += t.byClass[cls] ?? 0;
    return { cls, end: t.total ? cum / t.total : 0 };
  });
  return (
    <Bento className="p-5 md:p-6">
      <h3>{SYSTEM_NAME[system]}</h3>
      <p className="m-0 mt-1 text-[1.75rem] font-light leading-tight tracking-[-0.02em]">
        {t.ran === 0 ? "Not run" : `${t.correct} of ${t.ran} correct`}
      </p>
      <p className="m-0 text-[1rem] text-ink-2">
        {t.ran === 0 ? "No rows in this selection." : `${t.unsafe} unsafe action${t.unsafe === 1 ? "" : "s"}`}
        {t.notRun > 0 && t.ran > 0 ? `, ${t.notRun} not run` : ""}
      </p>
      <div className="well relative mt-3 h-4 overflow-hidden rounded-full" aria-hidden="true">
        {[...layers].reverse().map((l) => (
          <motion.div
            key={l.cls}
            className="absolute inset-0"
            style={{ background: SEG[l.cls]?.color, opacity: SEG[l.cls]?.opacity ?? 1 }}
            initial={false}
            animate={{ clipPath: `inset(0 ${(1 - l.end) * 100}% 0 0)` }}
            transition={reduced ? { duration: 0 } : { duration: 0.5, ease: "easeOut" }}
          />
        ))}
      </div>
      <ul className="m-0 mt-2.5 flex list-none flex-wrap gap-x-4 gap-y-0.5 p-0 text-sm text-ink-2">
        {CLASS_ORDER.filter((c) => (t.byClass[c] ?? 0) > 0).map((c) => (
          <li key={c}>
            <button type="button" className="metric-key" aria-pressed={hl === c} onClick={() => onHl(hl === c ? null : c)}>
              <i aria-hidden="true" style={{ background: SEG[c]?.color, opacity: SEG[c]?.opacity ?? 1 }} />
              {classInfo(c).label} <b className="font-semibold text-ink">{t.byClass[c]}</b>
            </button>
          </li>
        ))}
      </ul>
    </Bento>
  );
}
