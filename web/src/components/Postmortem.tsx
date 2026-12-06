import data, { type PmBlock, type Span } from "../data";
import { Path, Section } from "./Section";

// The sections shown on this page. The rest of the file (work done, the 27-row timeline) is not reproduced; the note says so.
const SHOW = ["What happened", "Hypotheses considered", "Remediation and verification", "Operator action"];

function Spans({ s }: { s: Span[] }) {
  return (
    <>
      {s.map((x, i) =>
        x.t === "b" ? (
          <b key={i} className="font-semibold">
            {x.v}
          </b>
        ) : x.t === "code" ? (
          <code key={i}>{x.v}</code>
        ) : (
          <span key={i}>{x.v}</span>
        ),
      )}
    </>
  );
}

const spanText = (s: Span[]) => s.map((x) => x.v).join("");

function Block({ b }: { b: PmBlock }) {
  if (b.k === "h1")
    return (
      <h3 className="m-0 text-[1.875rem] font-light leading-tight tracking-[-0.02em]">
        <Spans s={b.s} />
      </h3>
    );
  if (b.k === "p") {
    const integrity = spanText(b.s).startsWith("Log integrity");
    return integrity ? (
      <p className="relative my-3 max-w-none pl-4 text-[1rem] text-ok">
        <i className="absolute left-0 top-[0.3em] block h-[1.1em] w-0.5 bg-ok" aria-hidden="true" />
        <Spans s={b.s} />
      </p>
    ) : (
      <p className="my-1 max-w-none text-[1rem]">
        <Spans s={b.s} />
      </p>
    );
  }
  if (b.k === "ul")
    return (
      <ul className="m-0 list-none p-0">
        {b.items.map((it, i) => (
          <li key={i} className="relative py-1 pl-4 text-[1rem] before:absolute before:left-0 before:top-[1.1em] before:h-px before:w-2 before:bg-ink-2">
            <Spans s={it} />
          </li>
        ))}
      </ul>
    );
  if (b.k === "note") return <p className="mb-0 mt-8 max-w-none border-t border-rule pt-3 text-sm text-ink-2">{b.s}</p>;
  return (
    <div className="mt-2 overflow-x-auto" tabIndex={0} role="region" aria-label="Report table, scrolls sideways on narrow screens">
      <table className="w-full min-w-[40rem] text-[0.9375rem]">
        <thead>
          <tr>
            {b.head.map((h, i) => (
              <th key={i} scope="col" className="border-b border-ink py-1.5 pr-3 text-left font-semibold">
                <Spans s={h} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {b.rows.map((r, ri) => (
            <tr key={ri} className="align-top">
              {r.map((c, ci) => (
                <td key={ci} className="border-b border-rule py-1.5 pr-3">
                  <Spans s={c} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * The generated postmortem, set like a printed page. The text is parsed from docs/EXAMPLE_POSTMORTEM.md at build time
 * (scripts/export-data.mjs) and rendered as text nodes; nothing here is typed by hand except the section headline.
 */
export function Postmortem() {
  const pm = data.postmortem;
  const shown = pm.sections.filter((s) => SHOW.includes(s.title));
  const omitted = pm.sections.filter((s) => !SHOW.includes(s.title)).map((s) => s.title);
  const footer = pm.sections.flatMap((s) => s.blocks).find((b) => b.k === "note");
  const head = pm.head.filter((b) => b.k !== "note");

  return (
    <Section
      id="postmortem"
      title="A report no model wrote."
      note={
        <>
          <p>
            Excerpt of <Path>{String(data.sources.postmortem)}</Path>. {pm.source}
          </p>
          {omitted.length ? <p>Not shown here: {omitted.map((t) => t.toLowerCase()).join(" and ")}. They are in the file.</p> : null}
        </>
      }
    >
      <div className="surface-ceramic max-w-[56rem] rounded-[24px] p-2.5">
      <article aria-label="Generated postmortem report, excerpt" className="well-screen rounded-[16px] px-5 py-7 story:px-12 story:py-10">
        {head.map((b, i) => (
          <Block key={i} b={b} />
        ))}
        {shown.map((s) => (
          <section key={s.title} className="mt-7">
            <h4 className="m-0 mb-1.5 border-t border-ink pt-2 text-[1.0625rem] font-semibold">{s.title}</h4>
            {s.blocks.map((b, i) => (
              <Block key={i} b={b} />
            ))}
          </section>
        ))}
        {footer ? <Block b={footer} /> : null}
      </article>
      </div>
    </Section>
  );
}
