import { InlineCitations } from "./ClauseEvidence";
import type { ShowEvidence } from "./citations";
import type { RunDetail } from "./types";
import { ErrorBanner, Icon, Pill } from "./ui";

export function DealSummary({
  run,
  busy,
  assessmentReady,
  accepted,
  acceptedTitle,
  editText,
  error,
  needsReview,
  canAccept,
  onAccept,
  onEditTextChange,
  showEvidence,
}: {
  run: RunDetail;
  busy: boolean;
  assessmentReady: boolean;
  accepted: boolean;
  acceptedTitle: string;
  editText: string | null;
  error: string;
  needsReview: boolean;
  canAccept: boolean;
  onAccept?: () => void;
  onEditTextChange?: (text: string | null) => void;
  showEvidence: ShowEvidence;
}) {
  const summary = run.summary;
  const aiDraft = summary.ai_draft ?? (!summary.edited ? summary : undefined);
  const editing =
    assessmentReady && editText !== null && Boolean(onEditTextChange);
  const showSavedCopy = summary.text.trim() && summary.text !== aiDraft?.text;
  const draftText =
    aiDraft?.text.trim() ||
    aiDraft?.findings?.map((finding) => finding.text).join(" ");
  const draftCitations = aiDraft?.findings?.length
    ? aiDraft.findings.flatMap((finding) => finding.citations)
    : (aiDraft?.evidence_ids.map((evidence_id) => ({ evidence_id })) ?? []);
  const draftContent = draftText ? (
    <>
      <p className="clause-text">{draftText}</p>
      {draftCitations.length > 0 && (
        <div className="deal-summary-copy">
          <h3>Sources</h3>
          <p className="clause-text">
            <InlineCitations
              run={run}
              citations={draftCitations}
              showEvidence={showEvidence}
            />
          </p>
        </div>
      )}
    </>
  ) : null;

  return (
    <section
      className="panel panel-pad deal-summary"
      aria-labelledby="deal-summary-title"
    >
      {accepted && draftContent && (
        <details className="deal-summary-draft" key={summary.text}>
          <summary className="disclosure-heading">
            Draft AI deal summary
            <Icon name="arrow" size={16} />
          </summary>
          {draftContent}
        </details>
      )}
      <div className="section-title">
        <h2 id="deal-summary-title">
          {accepted || run.manual_review
            ? acceptedTitle
            : "Draft AI deal summary"}
        </h2>
        {onEditTextChange && !editing && (
          <div className="button-row">
            <button
              className="button secondary small"
              type="button"
              disabled={busy || !assessmentReady}
              onClick={() => onEditTextChange(summary.text)}
            >
              <Icon name="edit" size={13} />
              {summary.text.trim() || !assessmentReady
                ? "Edit summary"
                : "Write summary"}
            </button>
            {onAccept &&
              (!accepted || needsReview) &&
              (summary.text.trim() || !assessmentReady) && (
                <button
                  className="button primary small"
                  type="button"
                  disabled={!canAccept}
                  onClick={onAccept}
                >
                  Accept summary
                </button>
              )}
          </div>
        )}
      </div>
      {error && <ErrorBanner message={error} />}
      {!accepted &&
        (draftContent ||
          (assessmentReady ? (
            <p className="clause-text">
              {run.manual_review
                ? "Write a deal summary reflecting your clause decisions."
                : "The AI draft is unavailable for this review."}
            </p>
          ) : (
            <Pill value="pending">
              {run.matter_status === "failed" ? "Unavailable" : "Pending"}
            </Pill>
          )))}
      {accepted && !editing && <p className="clause-text">{summary.text}</p>}
      {needsReview && summary.text.trim() && onEditTextChange && (
        <p className="inline-alert deal-summary-copy" role="status">
          Check that the summary reflects the latest decisions before accepting
          it.
        </p>
      )}
      {editing ? (
        <div className="form-field deal-summary-copy">
          <label htmlFor="deal-summary-edit">Deal summary</label>
          <textarea
            id="deal-summary-edit"
            aria-describedby="deal-summary-guidance"
            value={editText ?? ""}
            onChange={(event) => onEditTextChange?.(event.target.value)}
            disabled={busy}
            autoFocus
            placeholder="Write an update for the account executive."
            required
          />
          <p className="form-hint" id="deal-summary-guidance">
            Aim for 3–5 sentences.
          </p>
          <div className="button-row">
            <button
              className="button secondary small"
              type="button"
              disabled={busy}
              onClick={() => onEditTextChange?.(null)}
            >
              Cancel edit
            </button>
            <button
              className="button primary small"
              type="button"
              disabled={!canAccept}
              onClick={onAccept}
            >
              Save summary
            </button>
          </div>
        </div>
      ) : !accepted && showSavedCopy ? (
        <div className="deal-summary-copy">
          <h3>Saved deal summary</h3>
          <p className="clause-text">{summary.text}</p>
        </div>
      ) : null}
    </section>
  );
}
