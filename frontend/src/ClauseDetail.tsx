import type { Clause, RunDetail } from "./types";
import { Icon, Pill, firstSentence, humanize, formatDate } from "./ui";
import { ClauseAssessment, hasClauseOverride } from "./ClauseAssessment";
import { ClauseEvidence, RecommendationReason } from "./ClauseEvidence";
import { InconclusiveDecision } from "./InconclusiveDecision";
import { ClauseWording } from "./ClauseWording";

export function ClauseDetail({
  clause,
  run,
  showEvidence,
  override,
  recordDecision,
  confirm,
  busy,
  isCounsel,
  documentCoveredEvidenceIds,
}: {
  clause: Clause;
  run: RunDetail;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
  override: () => void;
  recordDecision: (values: Record<string, unknown>) => Promise<void>;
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
  const uncertainty = (
    clause.original_assessment?.uncertainty ?? result.uncertainty
  ).find((finding) => finding !== "The AI assessment is inconclusive.");
  const uncertaintyText = (
    typeof uncertainty === "string" ? uncertainty : uncertainty?.text
  )?.trim();
  const shortUncertainty = firstSentence(
    uncertaintyText ||
      "The AI could not complete a recommendation from the available evidence.",
  );
  return (
    <section className="clause-content" aria-label={`Clause ${a.clause_ref}`}>
      <div className="clause-head">
        <div>
          <h2>
            Clause {a.clause_ref}: {a.clause_title || "Proposed amendment"}
          </h2>
          <p>
            {!run.manual_review &&
              `${humanize(result.materiality)} materiality`}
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
      {changed && !isCounsel && !clause.inconclusive && (
        <p className="source-note">
          {clause.original_assessment.recommendation !== result.recommendation
            ? `Commercial Counsel changed the recommendation from ${humanize(clause.original_assessment.recommendation)} to ${humanize(result.recommendation)}.`
            : "Commercial Counsel updated the assessment and kept the recommendation."}
        </p>
      )}
      {clause.inconclusive ? (
        <div className="panel assessment-card">
          <h3 className="card-heading">AI assessment</h3>
          <div className="assessment-row">
            <span className="assessment-row-label">Recommendation</span>
            <div className="assessment-row-value">
              <Pill value="pending">Inconclusive</Pill>
              <RecommendationReason
                reason={{
                  text: shortUncertainty,
                  citations:
                    typeof uncertainty === "string" ? [] : (uncertainty?.citations ?? []),
                }}
                run={run}
                showEvidence={showEvidence}
              />
            </div>
          </div>
        </div>
      ) : (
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
      )}
      {clause.previous_assessment && (
        <details className="revision-details">
          <summary>
            {clause.previous_assessment_verified
              ? "Previous AI assessment"
              : "Unverified AI draft"}
          </summary>
          <ClauseAssessment
            result={clause.previous_assessment}
            heading={null}
            run={run}
            showEvidence={showEvidence}
          />
        </details>
      )}
      {(changed || clause.inconclusive) &&
        clause.original_assessment.actual_change && (
          <details className="revision-details">
            <summary>Original AI assessment</summary>
            <ClauseAssessment
              result={clause.original_assessment}
              heading={null}
              showRecommendation={!clause.inconclusive}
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
      {clause.inconclusive ? (
        <InconclusiveDecision
          key={`${a.id}:${clause.version}`}
          clause={clause}
          disabled={busy || !isCounsel}
          documentsOpened={allRequiredDocumentsOpened}
          save={recordDecision}
        />
      ) : (
        <div className="panel review-actions">
          <div>
            <h3 className="review-actions-title">
              {clause.confirmed
                ? "You have reviewed this assessment"
                : "Your judgement"}
            </h3>
            {!isCounsel && (
              <p>
                Switch to Commercial Counsel to confirm or amend this assessment.
              </p>
            )}
            {isCounsel && !clause.confirmed && !allRequiredDocumentsOpened && (
              <p>Open the required documents to confirm this assessment.</p>
            )}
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
      )}
    </section>
  );
}
