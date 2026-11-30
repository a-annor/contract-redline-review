import type { Clause, RunDetail } from "./types";
import { Icon, humanize, formatDate } from "./ui";
import { ClauseAssessment, hasClauseOverride } from "./ClauseAssessment";
import { ClauseEvidence } from "./ClauseEvidence";
import { ClauseWording } from "./ClauseWording";

export function ClauseDetail({
  clause,
  run,
  showEvidence,
  override,
  confirm,
  busy,
  isCounsel,
  documentCoveredEvidenceIds,
}: {
  clause: Clause;
  run: RunDetail;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
  override: () => void;
  confirm: () => void;
  busy: boolean;
  isCounsel: boolean;
  documentCoveredEvidenceIds: string[];
}) {
  const { amendment: a, assessment: result } = clause;
  const covered = (id: string) =>
    run.evidence.some((item) => item.id === id) &&
    documentCoveredEvidenceIds.includes(id);
  const allRequiredDocumentsOpened =
    clause.required_evidence_ids.every(covered);
  const changed = hasClauseOverride(clause);
  return (
    <section className="clause-content" aria-label={`Clause ${a.clause_ref}`}>
      <div className="clause-head">
        <div>
          <h2>
            Clause {a.clause_ref}: {a.clause_title || "Proposed amendment"}
          </h2>
          <p>
            {humanize(result.materiality)} materiality
            {changed ? " · User override" : ""}
          </p>
        </div>
      </div>
      <ClauseWording amendment={a} run={run} showEvidence={showEvidence} />
      {a.revisions.length > 0 && (
        <details className="revision-details">
          <summary>
            View tracked changes <span>{a.revisions.length} revisions</span>
          </summary>
          <div>
            {a.revisions.map((revision, i) => (
              <p key={i}>
                <span
                  className={
                    revision.type.includes("del")
                      ? "deleted-text"
                      : "inserted-text"
                  }
                >
                  {revision.type.includes("del") ? "− " : "+ "}
                  {revision.text}
                </span>
                <small>
                  {revision.author}
                  {revision.date ? ` · ${formatDate(revision.date)}` : ""}
                </small>
              </p>
            ))}
          </div>
        </details>
      )}
      {a.discrepancies.length > 0 && (
        <div className="inline-alert">
          <strong>Markup and tracker differ.</strong>
          <ul className="flag-list">
            {a.discrepancies.map((item, i) => (
              <li key={i}>{item}</li>
            ))}
          </ul>
        </div>
      )}
      {changed && !isCounsel && (
        <p className="source-note">
          {clause.original_assessment.recommendation !== result.recommendation
            ? `Commercial Counsel changed the recommendation from ${humanize(clause.original_assessment.recommendation)} to ${humanize(result.recommendation)}.`
            : "Commercial Counsel updated the assessment and kept the recommendation."}
        </p>
      )}
      <ClauseAssessment
        result={result}
        heading={changed ? "Current assessment" : undefined}
        recommendationLabel={isCounsel ? "Recommendation" : "Decision"}
        reasoningLabel={
          !isCounsel && changed && result.rationale.trim()
            ? "Commercial Counsel’s comment"
            : undefined
        }
        run={run}
        showEvidence={showEvidence}
      />
      {changed && (
        <details className="revision-details">
          <summary>Original AI assessment</summary>
          <ClauseAssessment
            result={clause.original_assessment}
            heading={null}
            run={run}
            showEvidence={showEvidence}
          />
        </details>
      )}
      <ClauseEvidence
        run={run}
        amendment={a}
        assessment={result}
        requiredEvidenceIds={clause.required_evidence_ids}
        documentCoveredEvidenceIds={documentCoveredEvidenceIds}
        showEvidence={showEvidence}
      />
      <div className="panel review-actions">
        <div>
          <h3 className="review-actions-title">
            {clause.confirmed
              ? "You have reviewed this assessment"
              : "Your judgement"}
          </h3>
          <p>
            {isCounsel
              ? "Confirm the evidence-led position or record a reasoned override."
              : "Switch to Commercial Counsel to confirm or amend this assessment."}
          </p>
        </div>
        <div className="button-row">
          <button
            className="button secondary"
            disabled={busy || !isCounsel}
            onClick={override}
          >
            <Icon name="edit" size={13} />
            Override
          </button>
          <button
            className="button primary"
            disabled={
              busy ||
              !isCounsel ||
              clause.confirmed ||
              !allRequiredDocumentsOpened
            }
            onClick={confirm}
          >
            <Icon name="check" size={13} />
            {clause.confirmed ? "Confirmed" : "Confirm assessment"}
          </button>
        </div>
      </div>
    </section>
  );
}
