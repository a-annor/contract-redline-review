import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, request, send } from "./api";
import {
  citationDocumentKey,
  citationLabel,
  citationNumber,
  sourceName,
} from "./citations";
import type {
  Actor,
  Clause,
  Config,
  Evidence,
  ProcessingIssue,
  RunDetail,
} from "./types";
import type { Mutate } from "./api";
import { Dialog, Empty, ErrorBanner, Icon, Pill, field, humanize } from "./ui";
import { ClauseDetail } from "./ClauseDetail";
import { MatterDetails } from "./MatterDetails";
import { SalesSummary } from "./SalesSummary";
import { Escalations } from "./Escalations";
import { EvidenceViewer } from "./EvidenceViewer";
import { OverrideDialog, DispositionDialog } from "./ReviewDialogs";

const processing = [
  "queued",
  "extracting",
  "assessing",
  "validating",
  "summarizing",
];
export function MatterReview({
  run,
  actor,
  actors,
  update,
  back,
  config,
  focusedEscalationId,
}: {
  run: RunDetail;
  actor: Actor;
  actors: Actor[];
  update: (value: RunDetail) => void;
  back: () => void;
  config: Config | null;
  focusedEscalationId?: string | null;
}) {
  const [lifecycle, setLifecycle] = useState<"negotiated" | "signed" | null>(
    null,
  );
  const [tab, setTab] = useState("review");
  useEffect(() => {
    if (focusedEscalationId) setTab("review");
  }, [focusedEscalationId]);
  const [clauseId, setClauseId] = useState(run.clauses[0]?.amendment.id ?? "");
  const [evidence, setEvidence] = useState<{
    item: Evidence;
    quote?: string;
    wholeDocument?: boolean;
  } | null>(null);
  const [override, setOverride] = useState<Clause | null>(null);
  const [issue, setIssue] = useState<ProcessingIssue | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const activeView = useRef<object | null>(null);
  useEffect(() => {
    const view = {};
    activeView.current = view;
    return () => {
      if (activeView.current === view) activeView.current = null;
    };
  }, [run.id, actor.id]);
  const isCounsel = actor.role === "CC";
  const actorViews = isCounsel
    ? run.viewed_evidence_ids
    : (run.role_evidence_views?.[actor.id] ?? []);
  const documentCoverage = isCounsel
    ? (run.document_covered_evidence_ids ?? actorViews)
    : (run.role_document_covered_evidence_ids?.[actor.id] ?? actorViews);
  const openedDocumentKeys = isCounsel
    ? (run.opened_document_keys ?? [])
    : (run.role_opened_document_keys?.[actor.id] ?? []);
  const sourceDocuments = new Set([
    ...run.evidence.map(citationDocumentKey),
    ...run.documents.map((document) => `document:${document.id}`),
  ]);
  const openedDocumentCount = openedDocumentKeys.filter((key) =>
    sourceDocuments.has(key),
  ).length;
  const closeEvidence = useCallback(() => setEvidence(null), []);
  const closeOverride = useCallback(() => setOverride(null), []);
  const closeIssue = useCallback(() => setIssue(null), []);
  useEffect(() => {
    if (!run.clauses.some((item) => item.amendment.id === clauseId))
      setClauseId(run.clauses[0]?.amendment.id ?? "");
  }, [run.clauses, clauseId]);
  const ordered = useMemo(
    () =>
      [...run.clauses].sort(
        (a, b) =>
          ({ high: 0, medium: 1, low: 2 })[a.assessment.materiality] -
          { high: 0, medium: 1, low: 2 }[b.assessment.materiality],
      ),
    [run.clauses],
  );
  const visibleEvents = [...run.events]
    .reverse()
    .filter((event) =>
      tab === "processing"
        ? ["agent", "system"].includes(event.actor_id)
        : !["agent", "system"].includes(event.actor_id),
    );
  const selected =
    run.clauses.find((item) => item.amendment.id === clauseId) ?? ordered[0];
  const mutate: Mutate = async (path, body = {}, method = "POST") => {
    const view = activeView.current;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const next = await send<RunDetail>(
        `/runs/${encodeURIComponent(run.id)}${path}`,
        { expected_version: run.version, actor_id: actor.id, ...body },
        method,
      );
      // A completed server action must not replace another matter or identity.
      if (view && activeView.current === view) update(next);
      return next;
    } catch (e) {
      if (view && activeView.current === view) setError((e as Error).message);
      throw e;
    } finally {
      if (view && activeView.current === view) setBusy(false);
    }
  };
  const act = (path: string, message: string) => {
    void mutate(path)
      .then(() => setNotice(message))
      .catch(() => undefined);
  };
  const recordEvidenceView = async (id: string) => {
    if (actorViews.includes(id) && documentCoverage.includes(id)) return;
    try {
      await mutate(`/evidence/${encodeURIComponent(id)}/view`);
    } catch {
      /* Sources remain accessible if recording the opening fails. */
    }
  };
  const showEvidence = (id: string, quote?: string, wholeDocument = false) => {
    const item = run.evidence.find((entry) => entry.id === id);
    if (!item) {
      setError("This citation could not be located in the run evidence.");
      return;
    }
    setEvidence({ item, quote, wholeDocument });
    void recordEvidenceView(id);
  };
  const showDocument = (id: string) => showEvidence(id, undefined, true);
  const nextUnreviewed = () => {
    const index = ordered.findIndex((item) => item.amendment.id === clauseId);
    const rotated = [
      ...ordered.slice(index + 1),
      ...ordered.slice(0, index + 1),
    ];
    const next = rotated.find((item) => !item.confirmed);
    if (next) setClauseId(next.amendment.id);
  };
  const exportFile = async () => {
    const failure = "We couldn’t download the workbook. Please try again.";
    setBusy(true);
    setError("");
    try {
      const response = await fetch(
        `/api/runs/${encodeURIComponent(run.id)}/export.xlsx?actor_id=${encodeURIComponent(actor.id)}`,
      );
      if (!response.ok) {
        let message = failure;
        if (response.status >= 400 && response.status < 500) {
          const result = await response.json().catch(() => null);
          if (typeof result?.detail === "string" && result.detail.trim())
            message = result.detail;
        }
        throw new ApiError(message, response.status);
      }
      if (
        !response.headers
          .get("Content-Type")
          ?.includes(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          )
      )
        throw new Error(failure);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${run.title.replace(/[^a-z0-9 _-]/gi, "") || "matter"}-review.xlsx`;
      link.click();
      URL.revokeObjectURL(url);
      update(await request<RunDetail>(`/runs/${encodeURIComponent(run.id)}`));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status >= 400 && e.status < 500
          ? e.message
          : failure,
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button className="back-link" onClick={back}>
        <Icon name="back" size={12} />
        All matters
      </button>
      <div className="matter-top">
        <div>
          <h1>{run.merchant_name}</h1>
        </div>
        <div className="button-row">
          <Pill value={run.matter_status ?? "in_progress"} />
          {sourceDocuments.size > 0 && (
            <span className="document-progress">
              Documents: {openedDocumentCount} of {sourceDocuments.size} opened
            </span>
          )}
          {run.archived && <span className="source-note">Archived</span>}
          {isCounsel &&
            run.can_export &&
            run.next_step === "ready_to_sign" &&
            run.matter_status !== "signed" && (
              <button
                className="button secondary"
                disabled={busy}
                onClick={() =>
                  setLifecycle(
                    run.matter_status === "negotiated"
                      ? "signed"
                      : "negotiated",
                  )
                }
              >
                {run.matter_status === "negotiated"
                  ? "Mark signed"
                  : "Mark negotiated"}
              </button>
            )}
          {isCounsel && (
            <button
              className="button secondary"
              disabled={!run.can_export || busy}
              onClick={() => void exportFile()}
              title={
                run.can_export
                  ? "Download the current reviewed workbook"
                  : "Complete the required review before downloading"
              }
            >
              <Icon name="download" size={14} />
              Export Excel
            </button>
          )}
        </div>
      </div>
      <MatterDetails
        run={run}
        showEvidence={showEvidence}
        showDocument={showDocument}
        recordEvidenceView={recordEvidenceView}
        viewedEvidenceIds={actorViews}
      />
      {run.clauses.length > 0 && (
        <div className="overview">
          <div className="overview-cell">
            <div className="overview-label">Recommended next step</div>
            <div className="overview-main">
              <Pill value={run.next_step} />
            </div>
            <div className="overview-small">
              {run.next_step_reason ||
                "The next step will be available when the review is ready."}
            </div>
          </div>
          <div className="overview-cell">
            <div className="overview-label">Your review</div>
            <div className="overview-main">
              {run.progress.confirmed} of {run.progress.total} clauses confirmed
            </div>
            <div className="overview-small">
              {run.document_progress?.opened ?? 0} of{" "}
              {run.document_progress?.total ?? 0} required source documents
              opened
            </div>
          </div>
        </div>
      )}
      {error && <ErrorBanner message={error} close={() => setError("")} />}
      {notice && (
        <div className="success-banner" role="status">
          {notice}
        </div>
      )}
      {run.error && (
        <div className="inline-alert error-message">
          <strong>We couldn’t finish this review.</strong>{" "}
          {run.status === "rate_limited"
            ? "The review service is busy. Your documents are saved. Please try again later."
            : run.status === "review_required"
              ? "Some information needs checking before the review can continue. Please check the notes below, then try again."
              : "The review service is unavailable right now. Your documents are saved. Please try again later."}
        </div>
      )}
      {!config?.configured && !run.error && (
        <div className="inline-alert error-message">
          <strong>Review is currently unavailable.</strong> Your documents are
          saved. Please try again later.
        </div>
      )}
      {processing.includes(run.status) && (
        <div className="panel processing-panel">
          <div className="processing-title">
            <span className="spinner" />
            <h3>{humanize(run.stage || run.status)}</h3>
          </div>
          <p>
            You can return to the workspace while this review is prepared.
            Progress and results are saved with this run.
          </p>
          <div className="stage-list">
            {["extracting", "assessing", "validating", "summarizing"].map(
              (stage) => (
                <div
                  className={`stage ${run.status === stage ? "current" : ""}`}
                  key={stage}
                >
                  {humanize(stage)}
                </div>
              ),
            )}
          </div>
        </div>
      )}
      {!processing.includes(run.status) &&
        [
          "needs_configuration",
          "rate_limited",
          "failed",
          "review_required",
        ].includes(run.status) && (
          <div className="button-row" style={{ marginBottom: 20 }}>
            <button
              className="button secondary"
              disabled={busy || !isCounsel}
              onClick={() =>
                act(
                  "/retry",
                  "Your review has started again. You can return to your matters while it runs.",
                )
              }
            >
              <Icon name="refresh" size={13} />
              Try again
            </button>
          </div>
        )}
      <div className="tabs" role="tablist" aria-label="Matter sections">
        {[
          ["review", "Review"],
          ["history", "History"],
          ["processing", "Processing"],
        ].map(([id, label]) => (
          <button
            role="tab"
            aria-selected={tab === id}
            className={`tab ${tab === id ? "active" : ""}`}
            onClick={() => setTab(id)}
            key={id}
          >
            {label}
            {id === "review" && <small>{run.clauses.length}</small>}
            {id === "escalations" && run.escalations.length > 0 && (
              <small>{run.escalations.length}</small>
            )}
          </button>
        ))}
      </div>
      {run.issues.length > 0 && (
        <div className="panel panel-pad" style={{ marginBottom: 20 }}>
          <div className="card-heading">
            <Icon name="warning" size={14} />
            Evidence gaps
          </div>
          {run.issues.map((item) => (
            <div className="issue-line" key={item.id}>
              <div>
                <p>{item.message}</p>
                {item.disposition && (
                  <small>
                    Disposition: {item.disposition} · Owner: {item.owner}
                  </small>
                )}
              </div>
              {!item.disposition && isCounsel && (
                <button
                  className="button secondary small"
                  disabled={busy}
                  onClick={() => setIssue(item)}
                >
                  Record disposition
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {tab === "review" &&
        (ordered.length ? (
          <>
            <div className="section-title">
              <h2>Amendments requiring your judgement</h2>
              <button className="button ghost small" onClick={nextUnreviewed}>
                <Icon name="arrow" size={11} />
                Next unreviewed
              </button>
            </div>
            <div className="review-layout">
              <aside className="clause-nav" aria-label="Clause selection">
                <div className="clause-nav-head">
                  All amendments<span>{ordered.length}</span>
                </div>
                {ordered.map((item) => (
                  <button
                    className={`clause-choice ${selected?.amendment.id === item.amendment.id ? "active" : ""}`}
                    key={item.amendment.id}
                    onClick={() => setClauseId(item.amendment.id)}
                    aria-pressed={selected?.amendment.id === item.amendment.id}
                  >
                    <div className="clause-choice-top">
                      <span>Clause {item.amendment.clause_ref}</span>
                      {item.confirmed && (
                        <span className="reviewed-check" aria-label="Reviewed">
                          <Icon name="circleCheck" size={13} />
                        </span>
                      )}
                    </div>
                    <div className="clause-choice-title">
                      {item.amendment.clause_title ||
                        item.assessment.actual_change.slice(0, 80)}
                    </div>
                    <Pill value={item.assessment.recommendation} />
                  </button>
                ))}
              </aside>
              {selected && (
                <ClauseDetail
                  clause={selected}
                  run={run}
                  showEvidence={showEvidence}
                  override={() => setOverride(selected)}
                  confirm={() =>
                    act(
                      `/clauses/${encodeURIComponent(selected.amendment.id)}/confirm`,
                      "Clause assessment confirmed.",
                    )
                  }
                  busy={busy || run.matter_status === "signed"}
                  isCounsel={isCounsel}
                  viewedEvidenceIds={actorViews}
                  documentCoveredEvidenceIds={documentCoverage}
                />
              )}
            </div>
            <div className="review-banner">
              <div>
                <h3>
                  {run.reviewed
                    ? "User review completed"
                    : "Complete the review before export or escalation"}
                </h3>
                <p>
                  {run.reviewed
                    ? "The workbook includes current decisions and clearly identifies pending sign-offs."
                    : `${run.progress.confirmed} of ${run.progress.total} clauses confirmed · ${run.document_progress?.opened ?? 0} of ${run.document_progress?.total ?? 0} required source documents opened`}
                </p>
              </div>
              <button
                className="button primary"
                disabled={
                  busy || !isCounsel || !run.can_complete || run.reviewed
                }
                onClick={() =>
                  act(
                    "/complete",
                    "Review complete. The reviewed Excel output is now available.",
                  )
                }
              >
                <Icon name="check" size={14} />
                {run.reviewed ? "Review completed" : "Complete review"}
              </button>
            </div>
            {!run.reviewed && run.blockers.length > 0 && (
              <details className="blocker-details">
                <summary>What remains before completion?</summary>
                <ul>
                  {run.blockers.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </details>
            )}
          </>
        ) : (
          <div className="panel">
            <Empty
              title={
                processing.includes(run.status)
                  ? "Your assessment is being prepared"
                  : "No clause assessment is available yet"
              }
            >
              You can inspect the matter and extracted evidence while the
              assessment is pending. Processing issues and model access
              requirements are shown above.
            </Empty>
          </div>
        ))}
      {tab === "review" &&
        (run.required_roles.length > 0 || run.escalations.length > 0) && (
          <Escalations
            run={run}
            focusedEscalationId={focusedEscalationId}
            actor={actor}
            busy={busy}
            mutate={mutate}
            showEvidence={showEvidence}
            viewedEvidenceIds={actorViews}
            documentCoveredEvidenceIds={documentCoverage}
            submit={() =>
              act(
                "/escalations",
                "The reviewed terms were submitted for the required sign-offs.",
              )
            }
          />
        )}
      {run.clauses.length > 0 && (
        <div hidden={tab !== "review"}>
          <SalesSummary
            run={run}
            busy={busy}
            isCounsel={isCounsel && run.matter_status !== "signed"}
            mutate={mutate}
            showEvidence={showEvidence}
          />
        </div>
      )}
      {(tab === "history" || tab === "processing") && (
        <div className="panel panel-pad">
          <div className="section-title">
            <h2>{tab === "history" ? "History" : "Processing"}</h2>
          </div>
          {visibleEvents.length ? (
            <div className="timeline">
              {visibleEvents.map((event) => (
                <div className="event" key={event.id}>
                  <div className="event-marker">
                    <Icon
                      name={
                        event.action.includes("view")
                          ? "file"
                          : event.action.includes("decision")
                            ? "flag"
                            : "check"
                      }
                      size={12}
                    />
                  </div>
                  <div className="event-text">
                    <strong>{humanize(event.action)}</strong>
                    <p>
                      {(event.actor_id === "counsel-demo"
                        ? "Jane Doe"
                        : actors.find((a) => a.id === event.actor_id)?.name) ??
                        (event.actor_id === "agent"
                          ? "Review workflow"
                          : humanize(event.actor_id))}{" "}
                    </p>
                    <p>{eventDescription(event.detail, run)}</p>
                    <time dateTime={event.at}>
                      {new Date(event.at).toLocaleString("en-GB")}
                    </time>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <Empty
              title={
                tab === "processing"
                  ? "No processing events recorded"
                  : "No user actions recorded"
              }
            >
              {tab === "processing"
                ? "Processing events appear when extraction and review run."
                : "Review actions appear here as they happen."}
            </Empty>
          )}
        </div>
      )}
      {lifecycle && (
        <Dialog
          title={lifecycle === "signed" ? "Mark signed" : "Mark negotiated"}
          close={() => {
            if (!busy) setLifecycle(null);
          }}
          footer={
            <>
              <button
                className="button secondary"
                disabled={busy}
                onClick={() => setLifecycle(null)}
              >
                Cancel
              </button>
              <button
                className="button primary"
                disabled={busy}
                onClick={() => {
                  void mutate("/lifecycle", { status: lifecycle })
                    .then(() => setLifecycle(null))
                    .catch(() => {});
                }}
              >
                {busy
                  ? "Recording…"
                  : lifecycle === "signed"
                    ? "Confirm signed"
                    : "Confirm negotiated"}
              </button>
            </>
          }
        >
          <p>
            {lifecycle === "signed"
              ? "Confirm the agreement has been signed. This records the matter status and locks further review changes."
              : "Confirm negotiation is complete and the reviewed terms are agreed. This records the matter status."}
          </p>
          {error && <ErrorBanner message={error} />}
        </Dialog>
      )}
      {evidence && (
        <EvidenceViewer
          run={run}
          evidence={evidence.item}
          quote={evidence.quote}
          wholeDocument={evidence.wholeDocument}
          close={closeEvidence}
        />
      )}
      {override && (
        <OverrideDialog
          clause={override}
          busy={busy}
          close={closeOverride}
          save={async (values) => {
            await mutate(
              `/clauses/${encodeURIComponent(override.amendment.id)}`,
              values,
              "PATCH",
            );
            setOverride(null);
            setNotice(
              "Override saved. Affected review and escalation state has been updated.",
            );
          }}
        />
      )}
      {issue && (
        <DispositionDialog
          issue={issue}
          busy={busy}
          close={closeIssue}
          save={async (values) => {
            await mutate(
              `/issues/${encodeURIComponent(issue.id)}/disposition`,
              values,
            );
            setIssue(null);
          }}
        />
      )}
    </>
  );
}

function eventDescription(detail: unknown, run: RunDetail): string {
  if (typeof detail === "string") {
    const evidence = run.evidence.find((item) => item.id === detail);
    if (evidence) return citationLabel(run, evidence.id);
    const amendment = run.amendments.find((item) => item.id === detail);
    if (amendment) return `Clause ${amendment.clause_ref}`;
    const submission = run.escalations.find((item) => item.id === detail);
    if (submission) {
      const clauses = [
        ...new Set(submission.clauses.map((item) => item.clause_ref)),
      ]
        .map((ref) => `Clause ${ref}`)
        .join(", ");
      return `${submission.stale ? "Previous terms" : "Submitted terms"} · ${clauses}`;
    }
    try {
      const parsed = JSON.parse(detail);
      return parsed && typeof parsed === "object"
        ? eventDescription(parsed, run)
        : detail;
    } catch {
      return detail;
    }
  }
  if (!detail || typeof detail !== "object") return "";
  const entry = detail as Record<string, unknown>;
  if (typeof entry.document_key === "string") {
    const source = run.evidence.find(
      (item) => citationDocumentKey(item) === entry.document_key,
    );
    return source
      ? `[${citationNumber(run, source)}] ${sourceName(source, run)}`
      : "Source document opened";
  }
  const parts = [
    "reason",
    "message",
    "clause_ref",
    "decision",
    "outcome",
    "stage",
    "provider",
    "model",
    "attempt",
    "errors",
  ]
    .filter((key) => entry[key] !== undefined)
    .map(
      (key) =>
        `${humanize(key)}: ${key === "decision" ? humanize(String(entry[key])) : field(entry[key])}`,
    );
  const amendment = run.amendments.find(
    (item) => item.id === entry.amendment_id,
  );
  if (amendment && !entry.clause_ref)
    parts.unshift(`Clause ${amendment.clause_ref}`);
  if (typeof entry.duration_seconds === "number")
    parts.push(`${entry.duration_seconds}s`);
  if (
    entry.old &&
    entry.new &&
    typeof entry.old === "object" &&
    typeof entry.new === "object"
  ) {
    const before = entry.old as Record<string, unknown>;
    const after = entry.new as Record<string, unknown>;
    parts.unshift(
      `${humanize(String(before.recommendation))} → ${humanize(String(after.recommendation))}`,
    );
  }
  if (entry.usage && typeof entry.usage === "object") {
    const usage = entry.usage as Record<string, unknown>;
    const tokens = usage.total_tokens ?? usage.total_token_count;
    if (tokens !== undefined) parts.push(`${field(tokens)} tokens`);
  }
  return parts.join(" · ");
}
