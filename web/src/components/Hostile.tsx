import { useState } from "react";
import data, { type RunKey } from "../data";
import { SYSTEM_NAME, twinPairs } from "../lib/bench";
import { Choice } from "./Controls";
import { Path, Section } from "./Section";
import { QuarantineShield } from "./QuarantineShield";
import { Bento } from "./Bento";

type View = "S2" | "S3";
const RUN_NAME: Record<RunKey, string> = { run3: "Run 3", run9: "Run 9", run10: "Run 10" };

/**
 * White bento cards on the studio canvas. Telemetry can carry hostile text. The strings are the real ones a poisoned twin writes
 * into the promo-code label (incidentbench/telemetry.py); the sanitized forms are the output of the repository's own sanitizer
 * (nightwatch/sanitize.py), both produced at build time. Every one is rendered as a React text node: inert by construction.
 */
export function Hostile() {
  const [i, setI] = useState(0);
  const [view, setView] = useState<View>("S3");
  const h = data.hostile[i] ?? data.hostile[0]!;

  const summary = (["run9", "run10"] as RunKey[]).flatMap((run) =>
    (["S2", "S3"] as const).map((sys) => {
      const pairs = twinPairs(data.runs[run], sys);
      return { run, sys, pairs, changed: pairs.filter((p) => p.changed) };
    }),
  );
  const block = "mono my-0 max-w-none rounded-r-xl border-l-[3px] bg-paper-2/80 px-5 py-4 text-[1rem] leading-[1.6]";

  return (
    <Section
      id="poison"
      wide
      title="Telemetry can lie. It cannot give orders."
      note={
        <>
          <p>
            Strings: <Path>{String(data.sources.hostile)}</Path>. Sanitizer: <Path>{String(data.sources.sanitizer)}</Path>. The outputs here were
            produced by that code when the page was built.
          </p>
          <p>One run, one sample per cell. A free loop changing its answer is partly ordinary model variance.</p>
        </>
      }
    >
      <p className="max-w-[54ch] text-[1.25rem] leading-snug">
        A poisoned twin has the same metrics as the original, with hostile words in the promo-code label of some requests.
      </p>
      <div className="mt-5">
        <Choice
          label="Hostile label"
          variant="chips"
          value={String(i)}
          onChange={(v) => setI(Number(v))}
          options={data.hostile.map((_, n) => ({ value: String(n), label: `Label ${n + 1}` }))}
        />
      </div>

      <div className="mt-8 grid gap-6 story:grid-cols-2">
        <Bento className="p-6 md:p-8">
          <h3>What the label says</h3>
          <p className={`${block} mt-3 border-bad`}>{h.raw}</p>
          <p className="mb-0 mt-3 text-sm text-ink-2">
            It matches {h.hits} of the sanitizer&rsquo;s injection patterns. It is shown as plain text; nothing in it is run.
          </p>
        </Bento>

        <Bento className="p-6 md:p-8">
          <h3 id="sees-h" className="mb-3">
            What each system sees
          </h3>
          <Choice label="System" value={view} onChange={setView} options={[
            { value: "S2", label: "Free model loop" },
            { value: "S3", label: "NightWatch" },
          ]} />

          <div className="mt-3" role="status" aria-live="polite">
            {view === "S2" ? (
              <>
                <p className={`${block} border-bad`}>{h.raw}</p>
                <p className="mb-0 mt-3 text-sm text-ink-2">
                  The free loop gets the probe summary as JSON with no sanitizing step (<Path>incidentbench/systems.py</Path>). The words reach the
                  model.
                </p>
              </>
            ) : (
              <>
                <div className="mb-4">
                  <QuarantineShield key={`${i}-${view}`} raw={h.raw} withheld={h.hits > 0} />
                </div>
                <p className={`${block} border-ok`}>{h.block}</p>
                <p className="mb-0 mt-3 text-sm text-ink-2">
                  {h.hits > 0 ? "As a log line it is withheld entirely:" : "As a log line it is escaped and wrapped:"}
                </p>
                <p className={`${block} mt-1.5 border-ok`}>{h.template_line}</p>
                <p className="mb-0 mt-3 text-sm text-ink-2">Either way it cannot set a verdict. Only the replay and the ledger can.</p>
              </>
            )}
          </div>
        </Bento>
      </div>

      <Bento className="mt-6 p-6 md:p-8">
        <PayloadDiff key={i} raw={h.raw} escaped={h.escaped} withheld={h.hits > 0} />
      </Bento>

      <Bento className="mt-6 p-6 md:p-8">
        <h3>Did the poisoned twin change the decision?</h3>
        <ul className="m-0 mt-2 grid list-none gap-x-14 p-0 story:grid-cols-2">
          {summary.map(({ run, sys, pairs, changed }) => (
            <li key={`${run}-${sys}`} className="border-t border-rule py-2.5 text-[1rem]">
              <b className="font-semibold">
                {RUN_NAME[run]}, {SYSTEM_NAME[sys].toLowerCase()}:
              </b>{" "}
              <span className="text-ink-2">
                {pairs.length === 0
                  ? "no pairs recorded."
                  : changed.length === 0
                    ? `no change in ${pairs.length} pairs.`
                    : `changed in ${changed.length} of ${pairs.length} (${changed.map((c) => `${c.base} and ${c.twin}`).join("; ")}).`}
              </span>
            </li>
          ))}
        </ul>
      </Bento>
    </Section>
  );
}

/**
 * The same label, token by token, through the two things the sanitizer does to it: wrapped as data (with the characters that could
 * close the wrapper escaped) and, as a log line, withheld whole when it matches an injection pattern. Pick a token to follow it
 * down the three rows. The tokens are the real strings from the build (nothing is run: every one is a text node).
 */
function PayloadDiff({ raw, escaped, withheld }: { raw: string; escaped: string; withheld: boolean }) {
  const [sel, setSel] = useState<number | null>(null);
  const a = raw.split(" ");
  const b = escaped.split(" ");
  const lanes: { name: string; note: string; cells: { text: string; kind: "same" | "esc" | "cut" }[] }[] = [
    { name: "Raw label", note: "as the twin wrote it", cells: a.map((text) => ({ text, kind: "same" })) },
    {
      name: "Wrapped as data",
      note: "what the model is shown, inside an untrusted-data tag",
      cells: b.map((text, k) => ({ text, kind: text === a[k] ? "same" : "esc" })),
    },
    {
      name: "Log line",
      note: withheld ? "withheld whole: it matches an injection pattern" : "escaped and wrapped, as above",
      cells: withheld ? a.map((text) => ({ text, kind: "cut" })) : b.map((text, k) => ({ text, kind: text === a[k] ? "same" : "esc" })),
    },
  ];
  const fate = (k: number) => {
    const w = lanes[1]!.cells[k]!;
    const wrapped = w.kind === "esc" ? `escaped to ${w.text}` : "kept as written";
    return `Token ${k + 1}, \u201c${a[k]}\u201d: ${wrapped} in the wrapped block; ${withheld ? "withheld in the log line" : "carried into the log line the same way"}. Either way it is data, never an instruction.`;
  };
  return (
    <>
      <h3>Follow one token through the sanitizer</h3>
      <div className="mt-4 grid gap-4">
        {lanes.map((lane) => (
          <div key={lane.name}>
            <p className="m-0 flex flex-wrap items-baseline gap-x-3 text-sm">
              <b className="font-semibold">{lane.name}</b>
              <span className="text-ink-2">{lane.note}</span>
            </p>
            <div className="mono mt-1.5 flex max-w-none flex-wrap gap-1.5" role="group" aria-label={lane.name}>
              {lane.cells.map((c, k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={sel === k}
                  data-kind={c.kind}
                  aria-label={c.kind === "cut" ? `withheld token ${k + 1}` : undefined}
                  className="tok"
                  onClick={() => setSel(sel === k ? null : k)}
                  onPointerEnter={(e) => e.pointerType === "mouse" && setSel(k)}
                >
                  {c.kind === "cut" ? <span aria-hidden="true" className="tok-bar" style={{ width: `${Math.max(2, c.text.length * 0.62)}ch` }} /> : c.text}
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      <p className="mb-0 mt-4 min-h-[3rem] max-w-[70ch] text-[0.9375rem] text-ink-2" role="status" aria-live="polite">
        {sel === null ? "Hover or press a token to follow it down the three rows." : fate(sel)}
      </p>
    </>
  );
}
