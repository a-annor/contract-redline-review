import { EvidenceDocuments, InlineCitations } from "./ClauseEvidence";
import type { RunDetail } from "./types";

export function CoverNoteReview({
  run,
  documentCoveredEvidenceIds,
  showEvidence,
}: {
  run: RunDetail;
  documentCoveredEvidenceIds: string[];
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
}) {
  const original = run.matter.cover_note?.trim();
  const draft =
    run.assessment_draft?.version === run.version ? run.assessment_draft : null;
  const assessment = run.cover_note_assessment?.trim();
  const draftText = draft?.output.cover_note_assessment?.trim();
  const text = assessment || draftText;
  if (!original && !text) return null;

  const originalSource = run.evidence.find(
    (item) => item.kind === "context" && item.source_id === "cover_note",
  );
  const findings = assessment
    ? run.cover_note_findings
    : draft?.output.cover_note_findings;
  const citations = assessment
    ? run.cover_note_citations
    : (draft?.output.cover_note_citations ?? []);
  const evidenceIds = [
    ...(originalSource ? [originalSource.id] : []),
    ...citations.map((citation) => citation.evidence_id),
    ...(findings?.flatMap((finding) =>
      finding.citations.map((citation) => citation.evidence_id),
    ) ?? []),
  ];

  return (
    <section className="cover-note-review" aria-labelledby="cover-note-title">
      <div className="section-title">
        <h2 id="cover-note-title">Cover note</h2>
      </div>
      <div className="panel panel-pad">
        {original && (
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
        )}
        {text && (
          <div className="cover-note-section">
            <h3>{assessment ? "AI assessment" : "AI assessment draft"}</h3>
            {findings?.length ? (
              findings.map((finding, index) => (
                <p className="clause-text" key={index}>
                  {finding.text}
                  <InlineCitations
                    run={run}
                    citations={finding.citations}
                    showEvidence={showEvidence}
                  />
                </p>
              ))
            ) : (
              <>
                <p className="clause-text">{text}</p>
                {citations.length > 0 && (
                  <p className="clause-text">
                    Sources for this assessment
                    <InlineCitations
                      run={run}
                      citations={citations}
                      showEvidence={showEvidence}
                    />
                  </p>
                )}
              </>
            )}
          </div>
        )}
      </div>
      <EvidenceDocuments
        run={run}
        evidenceIds={evidenceIds}
        documentCoveredEvidenceIds={documentCoveredEvidenceIds}
        showEvidence={showEvidence}
      />
    </section>
  );
}
