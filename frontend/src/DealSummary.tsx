import { InlineCitations } from "./ClauseEvidence";
import type { RunDetail } from "./types";
import { ErrorBanner, Icon } from "./ui";

export function DealSummary({
  run,
  busy,
  accepted,
  editText,
  error,
  canAccept,
  onAccept,
  onEditTextChange,
  showEvidence,
}: {
  run: RunDetail;
  busy: boolean;
  accepted: boolean;
  editText: string | null;
  error: string;
  canAccept: boolean;
  onAccept?: () => void;
  onEditTextChange?: (text: string | null) => void;
  showEvidence: (id: string) => void;
}) {
  const summary = run.summary;
  const aiDraft = summary.ai_draft ?? (!summary.edited ? summary : undefined);
  const editing = editText !== null && Boolean(onEditTextChange);
  const showSavedCopy = summary.text.trim() && summary.text !== aiDraft?.text;
  const draftContent = aiDraft?.text.trim() ? (
    <p className="clause-text">
      {aiDraft.text}
      <InlineCitations
        run={run}
        citations={aiDraft.evidence_ids.map((evidence_id) => ({ evidence_id }))}
        showEvidence={showEvidence}
      />
    </p>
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
          {accepted ? "Accepted deal summary" : "Draft AI deal summary"}
        </h2>
        {onEditTextChange && !editing && (
          <div className="button-row">
            <button
              className="button secondary small"
              type="button"
              disabled={busy}
              onClick={() => onEditTextChange(summary.text)}
            >
              <Icon name="edit" size={13} />
              {summary.text.trim() ? "Edit summary" : "Write summary"}
            </button>
            {onAccept &&
              (!accepted || summary.stale) &&
              summary.text.trim() && (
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
        (draftContent || (
          <p className="clause-text">
            The AI draft is unavailable for this review.
          </p>
        ))}
      {accepted && !editing && <p className="clause-text">{summary.text}</p>}
      {summary.stale && summary.text.trim() && onEditTextChange && (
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
