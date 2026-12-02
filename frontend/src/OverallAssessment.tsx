import { useCallback, useState } from "react";
import type { ReviewDecisionAction, RunDetail } from "./types";
import { hasClauseOverride } from "./ClauseAssessment";
import { ClauseDecisionTable } from "./ClauseDecisionTable";
import { DealSummary } from "./DealSummary";
import { ReviewConfirmationDialog } from "./ReviewDialogs";
import { firstSentence, humanize, Icon, Pill } from "./ui";

function decisionHint(
  run: RunDetail,
  hasAssessment: boolean,
  summaryPending: boolean,
): string {
  if (!hasAssessment)
    return run.matter_status === "failed"
      ? "Retry the assessment before saving a review."
      : "Wait for the assessment before saving a review.";
  if (run.review_blockers.length === 0) {
    return summaryPending
      ? "Accept the deal summary before saving the review."
      : "";
  }
  if (run.document_progress.opened < run.document_progress.total) {
    return "Open the remaining required documents.";
  }
  if (run.progress.confirmed < run.progress.total) {
    return "Confirm the remaining clause assessments.";
  }
  return run.review_blockers[0] ?? "Check the outstanding review items.";
}

export function OverallAssessment({
  run,
  isCounsel,
  busy,
  saveSummary,
  completeReview,
  openClause,
  showEvidence,
}: {
  run: RunDetail;
  isCounsel: boolean;
  busy: boolean;
  saveSummary: (
    summary: string,
    nextStep: ReviewDecisionAction | null,
  ) => Promise<RunDetail>;
  completeReview: (
    action: ReviewDecisionAction,
    summary: string,
    submitEscalation: boolean,
  ) => Promise<RunDetail>;
  openClause: (id: string) => void;
  showEvidence: (id: string) => void;
}) {
  const [summaryDraft, setSummaryDraft] = useState<string | null>(null);
  const [summaryError, setSummaryError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmation, setConfirmation] = useState<{
    action: ReviewDecisionAction;
    summary: string;
  } | null>(null);
  const closeConfirmation = useCallback(() => {
    if (!busy) setConfirmation(null);
  }, [busy]);
  const recorded =
    run.review_decision?.version === run.version ? run.review_decision : null;
  const hasAssessment = run.status === "ready" && run.clauses.length > 0;
  const allConfirmed =
    hasAssessment && run.progress.confirmed === run.progress.total;
  const action = allConfirmed ? run.next_step : null;
  const hasCurrentEscalation = run.escalations.some(
    (submission) => !submission.stale && submission.version === run.version,
  );
  const savedOverride =
    run.reviewed && !hasCurrentEscalation && recorded?.action !== run.next_step
      ? recorded
      : null;
  const needsCounselDecision = run.clauses.some(
    (clause) => clause.inconclusive && !clause.confirmed,
  );
  const nextStep = needsCounselDecision
    ? null
    : (savedOverride?.action ?? run.next_step);
  const nextStepStatus =
    hasAssessment && !run.reviewed && !needsCounselDecision
      ? "Pending review"
      : null;
  const nextStepLabel = needsCounselDecision
    ? "Pending counsel review"
    : nextStep
      ? humanize(nextStep)
      : hasAssessment
        ? "Unresolved"
        : run.matter_status === "failed"
          ? "Unavailable"
          : "Pending";
  const nextStepReason = needsCounselDecision
    ? "Decide the inconclusive clauses before choosing the matter’s next step."
    : (savedOverride?.reason ?? run.next_step_reason).trim();
  const shortNextStepReason = firstSentence(nextStepReason);
  const furtherNextStepDetail = nextStepReason.slice(shortNextStepReason.length).trim();
  const changedClauses = run.clauses.filter(hasClauseOverride);
  const editable = isCounsel && run.matter_status !== "signed";
  const locked =
    !editable || busy || !hasAssessment || run.review_blockers.length > 0;
  const summaryAccepted =
    Boolean(run.summary.text.trim()) &&
    (run.summary.accepted ?? (run.reviewed || run.summary.edited));
  const acceptedNextStep = run.summary.accepted_next_step ?? run.next_step;
  const summaryNeedsReview =
    run.summary.stale ||
    (!run.reviewed &&
      summaryAccepted &&
      action !== null &&
      action !== acceptedNextStep);
  const summaryPending =
    !summaryAccepted || summaryNeedsReview || summaryDraft !== null;
  const archivedEscalation = Boolean(run.archived && action === "escalate");
  const reviewHint = archivedEscalation
    ? "Restore the matter before submitting an escalation."
    : allConfirmed && action === null
      ? "Resolve the remaining clause decisions before saving."
      : decisionHint(run, hasAssessment, summaryPending);
  const summaryText = summaryDraft ?? run.summary.text;
  const canSave =
    !run.reviewed &&
    !locked &&
    !archivedEscalation &&
    !summaryPending &&
    action !== null;
  const canAcceptSummary =
    editable && hasAssessment && !busy && Boolean(summaryText.trim());

  const acceptSummary = async () => {
    if (!canAcceptSummary) return;
    setSummaryError("");
    try {
      await saveSummary(summaryText.trim(), action ?? run.next_step);
      setSummaryDraft(null);
    } catch (e) {
      setSummaryError((e as Error).message);
    }
  };

  const submitEscalation = confirmation?.action === "escalate";
  const matchesConfirmation =
    confirmation &&
    confirmation.action === action &&
    confirmation.summary === run.summary.text.trim();

  const saveReview = async () => {
    if (!canSave || !confirmation || !matchesConfirmation) return;
    setNotice("");
    await completeReview(
      confirmation.action,
      confirmation.summary,
      submitEscalation,
    );
    setConfirmation(null);
    setNotice(
      submitEscalation
        ? "Review saved and escalation submitted."
        : "Review saved.",
    );
  };

  return (
    <>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canSave && action) {
            setConfirmation({
              action,
              summary: run.summary.text.trim(),
            });
          }
        }}
      >
        <section
          className="panel panel-pad overall-assessment"
          aria-labelledby="recommendations-title"
        >
          <div className="section-title">
            <h2 id="recommendations-title">Recommendations</h2>
          </div>
          <div className="matter-suggestion-heading">
            <h3>
              {nextStepStatus && nextStep ? "Proposed next step" : "Next step"}: {nextStepLabel}
            </h3>
            {nextStepStatus && <Pill value="pending">{nextStepStatus}</Pill>}
          </div>
          <p className="assessment-copy">{shortNextStepReason}</p>
          {furtherNextStepDetail && (
            <details className="revision-details">
              <summary>More about the next step</summary>
              <p className="clause-text">{furtherNextStepDetail}</p>
            </details>
          )}
          {hasAssessment && (changedClauses.length > 0 || savedOverride) && (
            <div className="matter-suggestion">
              <h4>Changed by Commercial Counsel</h4>
              <ul className="flag-list">
                {changedClauses.map(
                  ({ amendment, assessment, original_assessment }) => (
                    <li key={amendment.id}>
                      <strong>Clause {amendment.clause_ref}.</strong>{" "}
                      {original_assessment.recommendation !==
                      assessment.recommendation
                        ? `Changed from ${humanize(original_assessment.recommendation)} to ${humanize(assessment.recommendation)}.`
                        : assessment.counter_language &&
                            original_assessment.counter_language !==
                              assessment.counter_language
                          ? "Updated the counter-language."
                          : "Updated the assessment."}{" "}
                      {assessment.rationale}
                    </li>
                  ),
                )}
                {savedOverride && (
                  <li>
                    Matter next step changed from{" "}
                    {run.next_step ? humanize(run.next_step) : "Unresolved"} to{" "}
                    {humanize(savedOverride.action)}.
                  </li>
                )}
              </ul>
            </div>
          )}

          {(isCounsel || run.reviewed) && (
            <div className="context-section">
              <h3>Review decisions</h3>
              <ClauseDecisionTable run={run} openClause={openClause} />
              {!run.reviewed && (
                <>
                  <p
                    id="review-decision-hint"
                    className="matter-decision-hint"
                    role="status"
                    hidden={!reviewHint}
                  >
                    {reviewHint}
                  </p>
                  {hasAssessment && run.document_progress.available && (
                    <p className="source-note">
                      {run.document_progress.opened} of{" "}
                      {run.document_progress.total} required documents opened ·{" "}
                      {run.progress.confirmed} of {run.progress.total} clauses
                      confirmed
                    </p>
                  )}
                </>
              )}
            </div>
          )}
        </section>
        {(isCounsel || run.clauses.length > 0) && (
          <DealSummary
            run={run}
            busy={busy}
            assessmentReady={hasAssessment}
            accepted={summaryAccepted}
            acceptedTitle={
              isCounsel
                ? "Your deal summary"
                : "Commercial Counsel’s deal summary"
            }
            editText={summaryDraft}
            error={summaryError}
            needsReview={summaryNeedsReview}
            canAccept={canAcceptSummary}
            onAccept={editable ? () => void acceptSummary() : undefined}
            onEditTextChange={
              editable
                ? (text) => {
                    setSummaryError("");
                    setSummaryDraft(text);
                  }
                : undefined
            }
            showEvidence={showEvidence}
          />
        )}
        {editable && (
          <div className="review-save">
            {notice && (
              <div className="success-banner" role="status">
                {notice}
              </div>
            )}
            <div className="button-row">
              {editable && !run.reviewed && (
                <button
                  className="button primary"
                  type="submit"
                  disabled={!canSave}
                >
                  <Icon name="check" size={13} />
                  Save review
                </button>
              )}
            </div>
          </div>
        )}
      </form>
      {confirmation && (
        <ReviewConfirmationDialog
          sendEscalation={submitEscalation}
          busy={busy}
          canConfirm={Boolean(canSave && matchesConfirmation)}
          close={closeConfirmation}
          confirm={saveReview}
        />
      )}
    </>
  );
}
