import { useCallback, useState, type ReactNode } from "react";
import type { ReviewDecision, ReviewDecisionAction, RunDetail } from "./types";
import { hasClauseOverride } from "./ClauseAssessment";
import { ClauseDecisionTable } from "./ClauseDecisionTable";
import { DealSummary } from "./DealSummary";
import { ReviewConfirmationDialog } from "./ReviewDialogs";
import { humanize, Icon, Pill, Select } from "./ui";

const decisionOptions: ReviewDecisionAction[] = [
  "negotiate",
  "escalate",
  "ready_to_sign",
];
type Decision = Pick<ReviewDecision, "action" | "reason">;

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
  exportButton,
}: {
  run: RunDetail;
  isCounsel: boolean;
  busy: boolean;
  saveSummary: (
    summary: string,
    nextStep: ReviewDecisionAction | null,
  ) => Promise<RunDetail>;
  completeReview: (
    decision: Decision,
    summary: string,
    escalationComments: Record<string, string> | null,
  ) => Promise<RunDetail>;
  openClause: (id: string) => void;
  showEvidence: (id: string) => void;
  exportButton: ReactNode;
}) {
  const [selectedAction, setSelectedAction] =
    useState<ReviewDecisionAction | null>(null);
  const [editingNextStep, setEditingNextStep] = useState(false);
  const [comment, setComment] = useState("");
  const [summaryDraft, setSummaryDraft] = useState<string | null>(null);
  const [summaryError, setSummaryError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmation, setConfirmation] = useState<{
    decision: Decision;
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
  const suggestedStep = allConfirmed ? run.next_step : null;
  const canChoose = (option: ReviewDecisionAction) =>
    allConfirmed && (option === "negotiate" || option === suggestedStep);
  const hasAlternative =
    suggestedStep !== null &&
    decisionOptions.some(
      (option) => option !== suggestedStep && canChoose(option),
    );
  const showStepEditor =
    allConfirmed &&
    (suggestedStep === null || (hasAlternative && editingNextStep));
  const action =
    selectedAction && canChoose(selectedAction)
      ? selectedAction
      : suggestedStep;
  const isOverride = action !== null && action !== suggestedStep;
  const decisionReason = isOverride ? comment.trim() : null;
  const needsComment = isOverride && !decisionReason;
  const hasCurrentEscalation = run.escalations.some(
    (submission) => !submission.stale && submission.version === run.version,
  );
  const savedOverride =
    run.reviewed && !hasCurrentEscalation && recorded?.action !== run.next_step
      ? recorded
      : null;
  const draftOverride = !run.reviewed && isOverride;
  const nextStep = draftOverride
    ? action
    : (savedOverride?.action ?? run.next_step);
  const nextStepStatus = draftOverride
    ? "Unsaved override"
    : hasAssessment && !run.reviewed
      ? "Pending review"
      : null;
  const nextStepLabel = nextStep
    ? humanize(nextStep)
    : hasAssessment
      ? "Unresolved"
      : run.matter_status === "failed"
        ? "Unavailable"
        : "Pending";
  const nextStepReason = draftOverride
    ? decisionReason || "Add a reason for changing the next step."
    : (savedOverride?.reason ?? run.next_step_reason);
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
  const hint = decisionHint(run, hasAssessment, summaryPending);
  const archivedEscalation = Boolean(run.archived && action === "escalate");
  const reviewHint = archivedEscalation
    ? "Restore the matter before submitting an escalation."
    : hint;
  const hintId = reviewHint ? "review-decision-hint" : undefined;
  const summaryText = summaryDraft ?? run.summary.text;
  const canSave =
    !run.reviewed &&
    !locked &&
    !archivedEscalation &&
    !summaryPending &&
    !needsComment &&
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

  const submitEscalation = confirmation?.decision.action === "escalate";
  const matchesConfirmation =
    confirmation &&
    confirmation.decision.action === action &&
    confirmation.decision.reason === decisionReason &&
    confirmation.summary === run.summary.text.trim();

  const saveReview = async (comments: Record<string, string>) => {
    if (!canSave || !confirmation || !matchesConfirmation) return;
    setNotice("");
    await completeReview(
      confirmation.decision,
      confirmation.summary,
      submitEscalation ? comments : null,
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
              decision: { action, reason: decisionReason },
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
            <h3>Next step: {nextStepLabel}</h3>
            {nextStepStatus && <Pill value="pending">{nextStepStatus}</Pill>}
          </div>
          <p className="assessment-copy">{nextStepReason}</p>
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
                        : (original_assessment.counter_language ?? "") !==
                            (assessment.counter_language ?? "")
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
                  {editable && hasAlternative && (
                    <div className="matter-suggestion">
                      <button
                        className="button secondary small"
                        type="button"
                        disabled={locked}
                        aria-expanded={editingNextStep}
                        aria-controls={
                          showStepEditor ? "review-next-step-editor" : undefined
                        }
                        onClick={() => {
                          if (editingNextStep) {
                            setSelectedAction(null);
                            setComment("");
                          }
                          setEditingNextStep(!editingNextStep);
                        }}
                      >
                        {editingNextStep
                          ? "Cancel override"
                          : "Override next step"}
                      </button>
                    </div>
                  )}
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
                  {showStepEditor && (
                    <div
                      className="matter-decision-form"
                      id="review-next-step-editor"
                    >
                      <div className="form-field">
                        <label htmlFor="review-next-step">
                          Choose a review action
                        </label>
                        <Select
                          id="review-next-step"
                          label="Choose a review action"
                          describedBy={hintId}
                          value={action ?? ""}
                          placeholder="Choose a next step"
                          disabled={locked}
                          options={decisionOptions.map((option) => ({
                            value: option,
                            label: humanize(option),
                            disabled: !canChoose(option),
                          }))}
                          onChange={(value) =>
                            setSelectedAction(value as ReviewDecisionAction)
                          }
                        />
                      </div>
                      {isOverride && (
                        <div className="form-field">
                          <label htmlFor="review-decision-comment">
                            Reason for override (mandatory)
                          </label>
                          <textarea
                            id="review-decision-comment"
                            value={comment}
                            onChange={(event) => setComment(event.target.value)}
                            rows={3}
                            maxLength={2000}
                            required
                            disabled={locked}
                          />
                        </div>
                      )}
                    </div>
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
        {(editable || exportButton) && (
          <div className="review-save">
            {notice && (
              <div className="success-banner" role="status">
                {notice}
              </div>
            )}
            <div className="button-row">
              {exportButton}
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
          clauses={
            submitEscalation
              ? run.clauses.filter(
                  (clause) => clause.effective_action === "escalate",
                )
              : undefined
          }
          busy={busy}
          canConfirm={Boolean(canSave && matchesConfirmation)}
          close={closeConfirmation}
          confirm={saveReview}
        />
      )}
    </>
  );
}
