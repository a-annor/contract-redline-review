import { InlineCitations } from "./ClauseEvidence";
import type { RunDetail } from "./types";

export function CoverNoteReview({
  run,
  showEvidence,
}: {
  run: RunDetail;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
}) {
  const originalSource = run.evidence.find(
    (item) => item.kind === "context" && item.source_id === "cover_note",
  );
  const original = originalSource?.text.trim() || run.matter.cover_note?.trim();
  if (!original) return null;

  return (
    <section className="cover-note-review" aria-labelledby="cover-note-title">
      <div className="section-title">
        <h2 id="cover-note-title">Cover note</h2>
      </div>
      <div className="panel panel-pad">
        <div className="cover-note-section">
          <h3>Merchant counsel’s cover note</h3>
          <p className="clause-text">
            {original}
            {originalSource && (
              <InlineCitations
                run={run}
                citations={[{ evidence_id: originalSource.id }]}
                showEvidence={showEvidence}
              />
            )}
          </p>
        </div>
      </div>
    </section>
  );
}
