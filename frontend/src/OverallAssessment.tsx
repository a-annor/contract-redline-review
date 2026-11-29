import { useState } from "react";
import type { ReviewDecision, ReviewDecisionAction, RunDetail } from "./types";
import { DealSummary } from "./DealSummary";
import { ErrorBanner, humanize, Icon } from "./ui";

const decisionOptions: ReviewDecisionAction[] = [
  "negotiate",
  "escalate",
  "ready_to_sign",
];

function decisionHint(
  run: RunDetail,
  hasAssessment: boolean,
  hasComment: boolean,
  summaryPending: boolean,
): string {
  if (!hasAssessment)
    return "You can save a decision once the assessment is ready.";
  if (run.review_blockers.length === 0) {
    if (!hasComment) return "Add a comment to save your review.";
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
  save,
  showEvidence,
}: {
  run: RunDetail;
  isCounsel: boolean;
  busy: boolean;
  save: (
    decision: Pick<ReviewDecision, "action" | "reason"> | null,
    summary: string,
  ) => Promise<RunDetail>;
  showEvidence: (id: string) => void;
}) {
  const [selectedAction, setSelectedAction] =
    useState<ReviewDecisionAction | null>(null);
  const [comment, setComment] = useState("");
  const [summaryDraft, setSummaryDraft] = useState<string | null>(null);
  const [summaryError, setSummaryError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const recorded =
    run.review_decision?.version === run.version ? run.review_decision : null;
  const hasAssessment = run.status === "ready" && run.clauses.length > 0;
  const canChoose = (option: ReviewDecisionAction) =>
    hasAssessment && (option === "negotiate" || option === run.next_step);
  const action =
    selectedAction && canChoose(selectedAction)
      ? selectedAction
      : hasAssessment
        ? (run.next_step ?? "negotiate")
        : null;
  const editable = isCounsel && run.matter_status !== "signed";
  const locked =
    !editable || busy || !hasAssessment || run.review_blockers.length > 0;
  const summaryAccepted =
    Boolean(run.summary.text.trim()) &&
    (run.summary.accepted ?? (run.reviewed || run.summary.edited));
  const summaryPending =
    !summaryAccepted || run.summary.stale || summaryDraft !== null;
  const hint = decisionHint(
    run,
    hasAssessment,
    Boolean(comment.trim()),
    summaryPending,
  );
  const hintId = hint ? "review-decision-hint" : undefined;
  const summaryText = summaryDraft ?? run.summary.text;
  const canSave =
    !run.reviewed &&
    !locked &&
    !summaryPending &&
    Boolean(action && comment.trim());
  const canAcceptSummary =
    editable && hasAssessment && !busy && Boolean(summaryText.trim());

  const acceptSummary = async () => {
    if (!canAcceptSummary) return;
    setSummaryError("");
    try {
      await save(null, summaryText.trim());
      setSummaryDraft(null);
    } catch (e) {
      setSummaryError((e as Error).message);
    }
  };

  const saveReview = async () => {
    if (!canSave || !action) return;
    setError("");
    setNotice("");
    try {
      await save({ action, reason: comment.trim() }, run.summary.text.trim());
      setNotice("Review saved. You can now download the reviewed workbook.");
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void saveReview();
      }}
    >
      <section
        className="panel panel-pad overall-assessment"
        aria-labelledby="recommendations-title"
      >
        <div className="section-title">
          <h2 id="recommendations-title">Recommendations</h2>
        </div>
        <h3>
          {run.ai_recommendation?.action
            ? `AI-recommended next step: ${humanize(run.ai_recommendation.action)}`
            : "AI-recommended next step"}
        </h3>
        <p className="assessment-copy">
          {run.ai_recommendation?.reason ??
            (hasAssessment
              ? "Recommendation unavailable."
              : "Recommendation pending.")}
        </p>

        {(isCounsel || run.reviewed) && (
          <div className="context-section">
            <h3>
              {isCounsel ? "Review decision" : "Counsel’s review decision"}
            </h3>
            {run.reviewed ? (
              <>
                <p className="clause-text">
                  {recorded ? humanize(recorded.action) : "Review completed"}
                </p>
                {recorded && <p className="clause-text">{recorded.reason}</p>}
              </>
            ) : (
              <>
                <p
                  id="review-decision-hint"
                  className="matter-decision-hint"
                  role="status"
                  hidden={!hint}
                >
                  {hint}
                </p>
                {hasAssessment && run.document_progress.available && (
                  <p className="source-note">
                    {run.document_progress.opened} of{" "}
                    {run.document_progress.total} required documents opened ·{" "}
                    {run.progress.confirmed} of {run.progress.total} clauses
                    confirmed
                  </p>
                )}
                <div className="matter-decision-form">
                  <fieldset
                    className="matter-decision-options"
                    disabled={locked}
                    aria-describedby={hintId}
                  >
                    <legend>Next step</legend>
                    {decisionOptions.map((option) => (
                      <label className="matter-decision-option" key={option}>
                        <input
                          type="radio"
                          name="review-decision-action"
                          value={option}
                          checked={action === option}
                          onChange={() => setSelectedAction(option)}
                          disabled={!canChoose(option)}
                        />
                        {humanize(option)}
                      </label>
                    ))}
                  </fieldset>
                  <div className="form-field">
                    <label htmlFor="review-decision-comment">
                      Comment (mandatory)
                    </label>
                    <textarea
                      id="review-decision-comment"
                      value={comment}
                      onChange={(event) => setComment(event.target.value)}
                      rows={3}
                      maxLength={2000}
                      required
                      disabled={locked}
                      aria-describedby={hintId}
                    />
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </section>
      {run.clauses.length > 0 && (
        <DealSummary
          run={run}
          busy={busy}
          accepted={summaryAccepted}
          editText={summaryDraft}
          error={summaryError}
          canAccept={canAcceptSummary}
          onAccept={
            editable && hasAssessment ? () => void acceptSummary() : undefined
          }
          onEditTextChange={
            editable && hasAssessment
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
          {error && <ErrorBanner message={error} />}
          {notice && (
            <div className="success-banner" role="status">
              {notice}
            </div>
          )}
          {!run.reviewed && (
            <div className="button-row">
              <button
                className="button primary"
                type="submit"
                disabled={!canSave}
              >
                <Icon name="check" size={13} />
                Save review
              </button>
            </div>
          )}
        </div>
      )}
    </form>
  );
}
