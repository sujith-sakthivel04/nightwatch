import { Path } from "./Section";

/** The one statement section: a single sentence at display size L. Nothing else competes with it. */
export function Statement() {
  return (
    <section id="claim" aria-labelledby="claim-h" className="s tinted">
      <div className="frame sec">
        <h2 id="claim-h" className="display-l max-w-[22ch]">
          A model can suggest a fix. Only a replay and a ledger can say it is safe.
        </h2>
        <aside className="note">
          <p>
            Where this is enforced and where it stops: <Path>docs/ARCHITECTURE.md</Path> and <Path>docs/THREAT_MODEL.md</Path>.
          </p>
        </aside>
      </div>
    </section>
  );
}
