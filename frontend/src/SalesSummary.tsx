import { citationLabel } from "./citations";
import { useState, useEffect, useCallback } from "react";
import type { RunDetail } from "./types";
import type { Mutate } from "./api";
import { Dialog, ErrorBanner, Icon, Pill, roleNames } from "./ui";

export function SalesSummary({
  run,
  busy,
  isCounsel,
  mutate,
  showEvidence,
}: {
  run: RunDetail;
  busy: boolean;
  isCounsel: boolean;
  mutate: Mutate;
  showEvidence: (id: string) => void;
}) {
  const [text, setText] = useState(run.summary.text);
  const [savedText, setSavedText] = useState(run.summary.text);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [confirmRefresh, setConfirmRefresh] = useState(false);
  const closeRefresh = useCallback(() => setConfirmRefresh(false), []);
  const refresh = async () => {
    setRefreshing(true);
    setError("");
    try {
      const next = await mutate("/summary/refresh");
      setText(next.summary.text);
      setSavedText(next.summary.text);
      setConfirmRefresh(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setRefreshing(false);
    }
  };
  useEffect(() => {
    if (text === savedText) setText(run.summary.text);
    setSavedText(run.summary.text);
  }, [run.summary.text]);
  return (
    <div className="summary-grid">
      <div className="panel panel-pad">
        <div className="section-title">
          <h2>Sales update</h2>
        </div>
        {run.summary.stale && (
          <div className="inline-alert">
            Decisions have changed since this summary was prepared. Reconcile
            the text and save it before completing review.
          </div>
        )}
        {error && <ErrorBanner message={error} />}
        <div className="form-field">
          <label htmlFor="sales-summary">Deal summary</label>
          <textarea
            id="sales-summary"
            value={text}
            onChange={(event) => setText(event.target.value)}
            disabled={busy || refreshing || !isCounsel}
            placeholder="The summary will appear after the assessment is prepared."
          />
          <div className="form-hint">
            Aim for 3–5 sentences. No messages are sent from this workspace.
          </div>
        </div>
        <div className="button-row">
          <button
            className="button primary"
            disabled={
              busy ||
              refreshing ||
              !isCounsel ||
              !text.trim() ||
              (text === run.summary.text && !run.summary.stale)
            }
            onClick={() => {
              setError("");
              void mutate("/summary", { text: text.trim() }, "PUT").catch(
                (e: Error) => setError(e.message),
              );
            }}
          >
            <Icon name="check" size={13} />
            Save summary
          </button>
          <button
            className="button secondary"
            disabled={busy || refreshing || !isCounsel || !run.clauses.length}
            onClick={() => {
              if (run.summary.edited || text !== run.summary.text)
                setConfirmRefresh(true);
              else void refresh();
            }}
          >
            <Icon name="refresh" size={13} />
            {busy || refreshing ? "Working…" : "Refresh draft"}
          </button>
        </div>
        <div className="citations">
          {run.summary.evidence_ids.map((id) => (
            <button
              className="citation"
              key={id}
              onClick={() => showEvidence(id)}
            >
              <Icon name="file" size={12} />
              {citationLabel(run, id)}
            </button>
          ))}
        </div>
      </div>
      <div className="panel panel-pad" style={{ alignSelf: "start" }}>
        <div className="card-heading">Current position</div>
        <Pill value={run.next_step} />
        <div className="context-section">
          <h3>Outstanding sign-offs</h3>
          {run.required_roles.length ? (
            run.required_roles.map((role) => (
              <span className="role-chip" key={role}>
                {roleNames[role] ?? role}
              </span>
            ))
          ) : (
            <p className="form-hint">
              No additional roles currently identified.
            </p>
          )}
        </div>
        <p className="source-note">
          An exported review may contain pending escalations. It does not imply
          approval or readiness to sign.
        </p>
      </div>
      {confirmRefresh && (
        <Dialog
          title="Replace the summary draft?"
          subtitle="Refreshing prepares a new draft from the current decisions."
          close={closeRefresh}
          footer={
            <>
              <button
                className="button secondary"
                disabled={busy || refreshing}
                onClick={closeRefresh}
              >
                Keep my text
              </button>
              <button
                className="button primary"
                disabled={busy || refreshing}
                onClick={() => void refresh()}
              >
                Replace with new draft
              </button>
            </>
          }
        >
          <p className="assessment-copy">
            Your edited text will be replaced. If you prefer to preserve it,
            reconcile the current text and save the summary instead.
          </p>
          {error && <ErrorBanner message={error} />}
        </Dialog>
      )}
    </div>
  );
}
