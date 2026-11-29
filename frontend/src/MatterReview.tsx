import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, request, send } from "./api";
import {
  citationDocumentKey,
  citationLabel,
  citationNumber,
  evidenceLocation,
  sourceName,
  sourceUrl,
  type ShowEvidence,
} from "./citations";
import type {
  Actor,
  Clause,
  Config,
  Evidence,
  Event,
  ProcessingIssue,
  RunDetail,
} from "./types";
import type { Mutate } from "./api";
import { Dialog, Empty, ErrorBanner, Icon, Pill, field, humanize } from "./ui";
import { ClauseDetail } from "./ClauseDetail";
import { CoverNoteReview } from "./CoverNoteReview";
import { MatterDetails } from "./MatterDetails";
import { Escalations } from "./Escalations";
import { EvidenceViewer } from "./EvidenceViewer";
import { ExtractedReview } from "./ExtractedReview";
import { OverallAssessment } from "./OverallAssessment";
import { DispositionDialog, OverrideDialog } from "./ReviewDialogs";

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
  const processingTab = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (focusedEscalationId) setTab("review");
  }, [focusedEscalationId]);
  const [clauseId, setClauseId] = useState(run.clauses[0]?.amendment.id ?? "");
  const [evidence, setEvidence] = useState<{
    item: Evidence;
    quote?: string;
    wholeDocument?: boolean;
    highlightedPassages?: string[];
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
  useEffect(() => {
    if (
      !isCounsel ||
      tab !== "review" ||
      run.matter_status !== "ready_for_review"
    )
      return;
    let open = true;
    void send<RunDetail>(`/runs/${encodeURIComponent(run.id)}/review/start`, {
      expected_version: run.version,
      actor_id: actor.id,
    })
      .then((next) => {
        if (open) update(next);
      })
      .catch((error: Error) => {
        if (open) setError(error.message);
      });
    return () => {
      open = false;
    };
  }, [
    actor.id,
    isCounsel,
    run.id,
    run.matter_status,
    run.version,
    tab,
    update,
  ]);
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
  const mutate = async (
    path: Parameters<Mutate>[0],
    body: Parameters<Mutate>[1] = {},
    method = "POST",
    reportError = true,
  ) => {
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
      if (reportError && view && activeView.current === view) {
        setError((e as Error).message);
      }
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
  const recordEvidenceView = async (id: string, wholeDocument = false) => {
    if (
      documentCoverage.includes(id) &&
      (wholeDocument || actorViews.includes(id))
    )
      return;
    try {
      await mutate(`/evidence/${encodeURIComponent(id)}/view`, {
        whole_document: wholeDocument,
      });
    } catch {
      /* Sources remain accessible if recording the opening fails. */
    }
  };
  const showEvidence: ShowEvidence = (id, quote, wholeDocument = false, highlightedPassages) => {
    const item = run.evidence.find((entry) => entry.id === id);
    if (!item) {
      setError("This citation could not be located in the run evidence.");
      return;
    }
    const document = run.documents.find((doc) => doc.id === item.source_id);
    if (document && /\.docx$/i.test(document.filename)) {
      const download = window.document.createElement("a");
      download.href = sourceUrl(run.id, document.id);
      download.download = "";
      download.click();
      void recordEvidenceView(id, wholeDocument);
      return;
    }
    setEvidence({ item, quote, wholeDocument, highlightedPassages });
    void recordEvidenceView(id, wholeDocument);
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

  const nextLifecycle =
    run.matter_status === "negotiated" || run.matter_status === "escalated"
      ? "signed"
      : "negotiated";
  const exportButton = isCounsel ? (
    <button
      className="button secondary"
      type="button"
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
  ) : null;
  const escalations =
    tab === "review" && (run.can_submit || run.escalations.length > 0) ? (
      <Escalations
        run={run}
        focusedEscalationId={focusedEscalationId}
        actor={actor}
        busy={busy}
        mutate={mutate}
        showEvidence={showEvidence}
        documentCoveredEvidenceIds={documentCoverage}
        submit={async (comments) => {
          await mutate(
            "/escalations",
            { escalation_comments: comments },
            "POST",
            false,
          );
          setNotice(
            "The reviewed terms were submitted for the required sign-offs.",
          );
        }}
      />
    ) : null;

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
          {run.archived && <span className="pill archived">Archived</span>}
          <Pill value={run.matter_status} />
          {sourceDocuments.size > 0 && (
            <span className="document-progress">
              Documents: {openedDocumentCount} of {sourceDocuments.size} opened
            </span>
          )}
          {isCounsel &&
            run.can_export &&
            run.next_step === "ready_to_sign" &&
            run.matter_status !== "signed" && (
              <button
                className="button secondary"
                disabled={busy}
                onClick={() => setLifecycle(nextLifecycle)}
              >
                {nextLifecycle === "signed" ? "Mark signed" : "Mark negotiated"}
              </button>
            )}
          {exportButton}
        </div>
      </div>
      <MatterDetails
        run={run}
        showEvidence={showEvidence}
        showDocument={showDocument}
        recordEvidenceView={recordEvidenceView}
        viewedEvidenceIds={actorViews}
      />
      {error && <ErrorBanner message={error} close={() => setError("")} />}
      {notice && (
        <div className="success-banner" role="status">
          {notice}
        </div>
      )}
      {run.error && (
        <div className="inline-alert error-message">
          {run.status === "rate_limited"
            ? run.validation_errors?.length
              ? "The draft needs correction. The review service reached its usage limit before it could finish."
              : "The review service reached its usage limit. Your documents are saved."
            : run.status === "review_required"
              ? run.error.includes("could not be read in full")
                ? "A required attachment could not be read in full. Check the original and retry."
                : "Verity couldn’t verify the review. Your documents are saved."
              : run.status === "needs_configuration"
                ? `${processingProblem(run.error)} Your documents are saved.`
                : "The review service couldn’t finish. Your documents are saved. Try again later."}{" "}
          <button
            className="inline-alert-action"
            onClick={() => {
              setTab("processing");
              processingTab.current?.focus();
            }}
          >
            See review attempts
          </button>
        </div>
      )}
      {config?.configured === false &&
        run.status === "needs_configuration" &&
        !run.error && (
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
            ref={id === "processing" ? processingTab : undefined}
          >
            {label}
            {id === "review" && <small>{run.clauses.length}</small>}
            {id === "escalations" && run.escalations.length > 0 && (
              <small>{run.escalations.length}</small>
            )}
          </button>
        ))}
      </div>
      {tab === "review" && (
        <CoverNoteReview
          run={run}
          documentCoveredEvidenceIds={documentCoverage}
          showEvidence={showEvidence}
        />
      )}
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
              <h2 id="amendment-review-title" tabIndex={-1}>
                Amendment review
              </h2>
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
                  documentCoveredEvidenceIds={documentCoverage}
                />
              )}
            </div>
          </>
        ) : run.amendments.length ? (
          <ExtractedReview run={run} showEvidence={showEvidence} />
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
      {isCounsel && escalations}
      <div className="matter-recommendations" hidden={tab !== "review"}>
        <OverallAssessment
          key={`${run.id}:${run.version}`}
          run={run}
          isCounsel={isCounsel}
          busy={busy}
          saveSummary={(text, nextStep) => {
            const signOffCount = run.escalations
              .filter(
                (packet) => !packet.stale && packet.version === run.version,
              )
              .flatMap((packet) => packet.clauses)
              .reduce(
                (count, clause) => count + Object.keys(clause.decisions).length,
                0,
              );
            return mutate(
              "/summary",
              {
                text,
                next_step: nextStep,
                expected_sign_off_count: signOffCount,
              },
              "PUT",
              false,
            );
          }}
          completeReview={(decision, summary, escalationComments) =>
            mutate(
              "/complete",
              {
                ...decision,
                expected_summary_text: summary,
                submit_escalation: escalationComments !== null,
                escalation_comments: escalationComments ?? {},
              },
              "POST",
              false,
            )
          }
          openClause={(id) => {
            setClauseId(id);
            const heading = document.getElementById("amendment-review-title");
            heading?.focus({ preventScroll: true });
            heading?.scrollIntoView({ block: "start" });
          }}
          showEvidence={showEvidence}
          exportButton={exportButton}
        />
      </div>
      {!isCounsel && escalations}
      {(tab === "history" || tab === "processing") && (
        <div className="panel panel-pad">
          <div className="section-title">
            <h2>{tab === "history" ? "History" : "Processing"}</h2>
          </div>
          {visibleEvents.length ? (
            <div className="timeline">
              {visibleEvents.map((event) => {
                const processing = tab === "processing";
                const {
                  title,
                  description,
                  modelSize,
                  checks,
                }: ProcessingEntry = processing
                  ? processingEvent(event)
                  : {
                      title: humanize(event.action),
                      description: eventDescription(event.detail, run),
                    };
                return (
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
                      <div className="event-heading">
                        <strong>{title}</strong>
                        {modelSize && <Pill>{modelSize}</Pill>}
                      </div>
                      {!processing && (
                        <p>
                          {(event.actor_id === "counsel-demo"
                            ? "Jane Doe"
                            : actors.find((a) => a.id === event.actor_id)
                                ?.name) ?? humanize(event.actor_id)}
                        </p>
                      )}
                      {description && <p>{description}</p>}
                      {!!checks?.length && (
                        <details className="blocker-details">
                          <summary>Check details</summary>
                          <ul>
                            {checks.map((check) => (
                              <li key={check}>
                                {reviewCheckLabel(check, run)}
                              </li>
                            ))}
                          </ul>
                        </details>
                      )}
                      <time dateTime={event.at}>
                        {new Date(event.at).toLocaleString("en-GB")}
                      </time>
                    </div>
                  </div>
                );
              })}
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
          key={evidence.item.id}
          run={run}
          evidence={evidence.item}
          quote={evidence.quote}
          wholeDocument={evidence.wholeDocument}
          highlightedPassages={evidence.highlightedPassages}
          close={closeEvidence}
        />
      )}
      {override && (
        <OverrideDialog
          clause={override}
          reviewCompleted={run.reviewed}
          hasCurrentEscalation={run.escalations.some(
            (submission) =>
              !submission.stale && submission.version === run.version,
          )}
          busy={busy}
          close={closeOverride}
          save={async (values) => {
            await mutate(
              `/clauses/${encodeURIComponent(override.amendment.id)}`,
              values,
              "PATCH",
            );
            setOverride(null);
            setNotice("Override saved.");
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

type ProcessingEntry = {
  title: string;
  description: string;
  modelSize?: "Small" | "Large";
  checks?: string[];
};

function processingEvent(event: Event): ProcessingEntry {
  let data: Record<string, unknown> = {};
  const detail = typeof event.detail === "string" ? event.detail : "";
  if (detail.startsWith("{")) {
    try {
      data = JSON.parse(detail);
    } catch {
      // Older audit entries may contain only a short status message.
    }
  }
  const attempt =
    typeof data.attempt === "number" ? `Attempt ${data.attempt}` : "";
  const group =
    typeof data.batch === "number" && typeof data.batches === "number"
      ? `Group ${data.batch} of ${data.batches}`
      : typeof data.part === "number" && typeof data.parts === "number"
        ? `Part ${data.part} of ${data.parts}`
        : "";
  const task =
    data.task === "summary"
      ? "Deal summary"
      : data.task === "attachment_review"
        ? "Attachment review"
        : "Review";
  const errors = Array.isArray(data.errors)
    ? data.errors.filter((item): item is string => typeof item === "string")
    : [];
  const reason = typeof data.reason === "string" ? data.reason : detail;
  const model =
    typeof data.model === "string"
      ? data.model.replace(/^google\//, "").replace(/:free$/, "")
      : "";
  const modelSize =
    model === "gemma-4-26b-a4b-it"
      ? "Small"
      : model === "gemma-4-31b-it"
        ? "Large"
        : undefined;

  switch (event.action) {
    case "stage_started":
      return { title: detail, description: "" };
    case "extraction_completed":
      return {
        title: "Documents read",
        description: detail.replace("actual amendments", "amendments"),
      };
    case "model_completed":
      return {
        title:
          data.task === "attachment_review"
            ? "Attachment section reviewed"
            : "Review draft received",
        description: [group, attempt].filter(Boolean).join(" · "),
        modelSize,
      };
    case "validation_completed":
      return {
        title: errors.length
          ? "Draft needs correction"
          : "Draft passed its checks",
        description: [group, attempt, describeDraftChecks(errors)]
          .filter(Boolean)
          .join(" · "),
        checks: errors,
      };
    case "model_attempt_failed":
      return {
        title: `${task} attempt stopped`,
        description: [
          group,
          attempt,
          Array.isArray(data.quotas) && data.quotas.includes("daily")
            ? "The review service reached its daily allowance."
            : processingProblem(reason),
        ]
          .filter(Boolean)
          .join(" · "),
      };
    case "model_retry_scheduled":
      return {
        title: "Retry scheduled",
        description: [
          group,
          attempt,
          typeof data.delay_seconds === "number"
            ? `Wait ${Math.ceil(data.delay_seconds)} seconds`
            : "",
        ]
          .filter(Boolean)
          .join(" · "),
      };
    case "summary_generated":
      return { title: "Deal summary drafted", description: attempt, modelSize };
    case "summary_unavailable":
      return {
        title: "Deal summary unavailable",
        description: processingProblem(reason),
      };
    case "source_review_prepared":
      return { title: "Source-checked draft prepared", description: detail };
    case "source_review_note":
      return { title: "Source review note", description: detail };
    case "review_prepared":
      return { title: "Ready for counsel review", description: "" };
    case "assessment_invalidated":
      return {
        title: "Documents changed",
        description: "A new assessment is needed.",
      };
    case "run_blocked":
      return { title: "Review paused", description: processingProblem(reason) };
    case "run_failed":
    case "run_interrupted":
      return {
        title: "Review interrupted",
        description: "You can try again using the saved documents.",
      };
    default:
      return { title: humanize(event.action), description: "" };
  }
}

function reviewCheckLabel(error: string, run: RunDetail): string {
  return error.replace(/\b[\w-]+\b/g, (token) => {
    const amendment = run.amendments.find((item) => item.id === token);
    if (amendment) return `Clause ${amendment.clause_ref}`;
    const source = run.evidence.find((item) => item.id === token);
    return source
      ? `${sourceName(source, run)} · ${evidenceLocation(source, run)}`
      : token;
  });
}

function processingProblem(reason: string): string {
  if (/install the Gemma tokenizer/i.test(reason))
    return "The review setup is missing a required tokenizer. Ask your workspace administrator to run setup again.";
  if (/local token limits require a Gemma 4 model/i.test(reason))
    return "The current model cannot use this workspace’s token settings. Ask your workspace administrator to check the setup.";
  if (/could not be read in full/i.test(reason))
    return "A required attachment could not be read in full. Check the original and retry.";
  if (/exceeds the (?:model’s input|assessment) allowance/i.test(reason))
    return "The clauses need more evidence than the review service can handle together.";
  if (/quota|\blimit\b/i.test(reason))
    return "The review service reached its usage limit.";
  if (
    /needs correction|no final (?:structured )?answer|malformed/i.test(reason)
  )
    return "The draft did not pass its checks.";
  if (/could not be reached|HTTP 5\d\d/i.test(reason))
    return "The review service was temporarily unavailable.";
  return "The review service couldn’t finish this step.";
}

function describeDraftChecks(errors: string[]): string {
  if (!errors.length) return "";
  const checks = [
    [
      /quote does not match source/i,
      "Some quotations did not match their sources.",
    ],
    [
      /policy (?:passage|reference|rule)|fallback ID|cite the policy/i,
      "Some playbook references were missing or incorrect.",
    ],
    [
      /escalation role|sign-off role/i,
      "Some proposed escalation roles did not match the playbook.",
    ],
    [
      /no final (?:structured )?answer|malformed JSON/i,
      "The service did not return a usable draft.",
    ],
  ] as const;
  const count =
    errors.length === 1 ? "1 check failed." : `${errors.length} checks failed.`;
  return [
    count,
    ...checks
      .filter(([pattern]) => errors.some((error) => pattern.test(error)))
      .map(([, message]) => message),
  ].join(" ");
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
  return parts.join(" · ");
}
