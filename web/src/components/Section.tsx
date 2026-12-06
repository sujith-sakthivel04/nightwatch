import type { ReactNode } from "react";

export type Tone = "plain" | "tinted" | "inked";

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
  return (
    <section id={id} aria-labelledby={`${id}-h`} className={`s ${tone}`}>
      {tone === "plain" ? (
        <div className="frame">
          <div className="divider" aria-hidden="true" />
        </div>
      ) : null}
      <div className={`frame sec ${wide ? "sec-wide" : ""}`}>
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
