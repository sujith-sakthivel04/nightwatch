import type { ReactNode } from "react";

export type Tone = "plain" | "tinted" | "inked";

/** The chapters after the hero, in page order. Each opens with a small chrome badge; sections are only as tall as their content. */
const CHAPTERS = [
  { id: "how", label: "Decisions" },
  { id: "poison", label: "Hostile input" },
  { id: "results", label: "Results" },
  { id: "console", label: "Console" },
  { id: "postmortem", label: "Postmortem" },
  { id: "apply", label: "Applying" },
  { id: "limits", label: "Limits" },
];

/**
 * A page section: a headline, a body, and a margin column that carries sources and caveats.
 * Plain sections start with the tick divider; tinted and inked ones are bands (the band edge is the divider).
 * `wide` puts the note beside the headline and lets the body use the full width.
 */
export function Section({
  id,
  title,
  tone = "plain",
  wide = false,
  note,
  children,
}: {
  id: string;
  title: ReactNode;
  tone?: Tone;
  wide?: boolean;
  note?: ReactNode;
  children: ReactNode;
}) {
  const n = CHAPTERS.findIndex((c) => c.id === id);
  return (
    <section id={id} aria-labelledby={`${id}-h`} className={`s ${tone}`}>
      {tone === "plain" ? (
        <div className="frame">
          <div className="divider" aria-hidden="true" />
        </div>
      ) : null}
      <div className={`frame sec ${wide ? "sec-wide" : ""}`}>
        {n >= 0 ? (
          <span className="badge-chrome mb-4 self-start" aria-hidden="true">
            {String(n + 1).padStart(2, "0")} / {String(CHAPTERS.length).padStart(2, "0")} <i /> {CHAPTERS[n]?.label}
          </span>
        ) : null}
        <h2 id={`${id}-h`}>{title}</h2>
        <div className="sec-body mt-5">{children}</div>
        {note ? <Note>{note}</Note> : null}
      </div>
    </section>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return <aside className="note">{children}</aside>;
}

/** A file path or id, set in mono. */
export function Path({ children }: { children: ReactNode }) {
  return <code>{children}</code>;
}
