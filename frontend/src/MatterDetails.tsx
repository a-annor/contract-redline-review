import {
  citationNumber,
  citationDocumentKey,
  sourceName,
  sourceUrl,
  fieldLabel,
} from "./citations";
import type { RunDetail } from "./types";
import { Icon, humanize } from "./ui";
import { dealDetails } from "./dealDetails";
import { InlineCitations } from "./ClauseEvidence";

/** Supplied matter metadata stays visible; absent optional values take no space. */
export function MatterDetails({
  run,
  showEvidence,
  showDocument,
  recordEvidenceView,
}: {
  run: RunDetail;
  showEvidence: (id: string, quote?: string) => void;
  showDocument: (id: string) => void;
  recordEvidenceView: (id: string, wholeDocument?: boolean) => Promise<void>;
  viewedEvidenceIds: string[];
}) {
  const m = run.matter;
  // These review checks belong with the cover note and clause assessments.
  const additionalDetails = (run.facts ?? []).filter(
    ({ name }) => name !== "order_form_exists" && name !== "approval_valid",
  );
  const registrySource = run.evidence.find(
    (evidence) => evidence.kind === "metadata",
  );
  const documentStatus: Record<string, string> = {
    complete: "Completed",
    partial: "Failed",
    failed: "Failed",
    processing: "Reading document",
  };
  const standardSources = run.evidence.filter(
    (evidence, index, all) =>
      (["policy", "baseline"].includes(evidence.kind) ||
        citationDocumentKey(evidence) === "record:input") &&
      all.findIndex(
        (item) => citationDocumentKey(item) === citationDocumentKey(evidence),
      ) === index,
  );
  const recordSources = run.evidence.filter(
    (evidence, index, all) =>
      !standardSources.some(
        (source) =>
          citationDocumentKey(source) === citationDocumentKey(evidence),
      ) &&
      !run.documents.some((document) => document.id === evidence.source_id) &&
      all.findIndex(
        (item) => citationDocumentKey(item) === citationDocumentKey(evidence),
      ) === index,
  );
  const matterDocuments = run.documents.filter(
    (document) =>
      !standardSources.some((evidence) => evidence.source_id === document.id),
  );
  return (
    <section
      className="panel panel-pad"
      aria-label="Deal details"
      style={{ marginBottom: 20 }}
    >
      <div className="section-title">
        <h2>Deal details</h2>
      </div>
      <p className="source-note" style={{ marginBottom: 18 }}>
        {registrySource ? (
          <button
            className="text-button registry-source-link"
            onClick={() => showDocument(registrySource.id)}
          >
            From deal registry [{citationNumber(run, registrySource)}]
          </button>
        ) : (
          "From deal registry"
        )}
      </p>
      <div className="detail-grid">
        {dealDetails(m).map(({ label, value }) => (
          <div className="detail-item" key={label}>
            <small>{label}</small>
            <p>{value}</p>
          </div>
        ))}
      </div>
      {additionalDetails.length > 0 && (
        <div className="context-section">
          <h3>Additional deal details</h3>
          <div className="detail-grid">
            {additionalDetails.map((fact, index) => (
              <div className="detail-item" key={`${fact.name}-${index}`}>
                <small>{fieldLabel(fact.name)}</small>
                <p>
                  {fact.value.toLowerCase() === "true"
                    ? "Yes"
                    : fact.value.toLowerCase() === "false"
                      ? "No"
                      : fact.value}
                  {fact.citations.length ? (
                    <InlineCitations
                      run={run}
                      citations={fact.citations}
                      showEvidence={showEvidence}
                    />
                  ) : (
                    <span className="uncited">Uncited</span>
                  )}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
      {(recordSources.length > 0 || matterDocuments.length > 0) && (
        <div className="context-section">
          <h3>Uploaded documents</h3>
          <div className="doc-list">
            {recordSources.map((evidence) => (
              <div className="doc-line" key={citationDocumentKey(evidence)}>
                <button
                  className="document-citation"
                  onClick={() => showDocument(evidence.id)}
                >
                  [{citationNumber(run, evidence)}] {sourceName(evidence, run)}
                </button>
              </div>
            ))}
            {matterDocuments.map((document) => {
              const evidence = run.evidence.find(
                (item) => item.source_id === document.id,
              );
              const filename = document.filename.split(/[\\/]/).pop();
              const url = sourceUrl(run.id, document.id);
              const recordOpening = () => {
                if (evidence) void recordEvidenceView(evidence.id, true);
              };
              return (
                <div className="doc-line" key={document.id}>
                  <div className="document-description">
                    <div className="document-title">
                      {/\.docx$/i.test(document.filename) ? (
                        <a
                          className="document-citation"
                          href={url}
                          download
                          onClick={recordOpening}
                          aria-label={`Download ${filename}`}
                        >
                          {evidence && `[${citationNumber(run, evidence)}] `}
                          {filename} <Icon name="download" size={13} />
                        </a>
                      ) : (
                        <>
                          {evidence ? (
                            <button
                              className="document-citation"
                              onClick={() => showEvidence(evidence.id)}
                            >
                              [{citationNumber(run, evidence)}] {filename}
                            </button>
                          ) : (
                            <strong>{filename}</strong>
                          )}
                          <a
                            className="icon-button"
                            href={url}
                            target={`verity-source-${encodeURIComponent(run.id)}-${encodeURIComponent(document.id)}`}
                            onClick={recordOpening}
                            aria-label={`Open original ${document.filename}`}
                          >
                            <Icon name="external" size={13} />
                          </a>
                        </>
                      )}
                    </div>
                    <p className="source-note">
                      {documentStatus[document.status] ??
                        humanize(document.status)}
                    </p>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
      {standardSources.length > 0 && (
        <div className="context-section">
          <h3>Standard documents</h3>
          <div className="doc-list">
            {standardSources.map((evidence) => (
              <div className="doc-line" key={evidence.source_id}>
                <button
                  className="document-citation"
                  onClick={() => showDocument(evidence.id)}
                >
                  [{citationNumber(run, evidence)}] {sourceName(evidence, run)}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
      {m.other_context && (
        <div className="context-section">
          <h3>Additional context</h3>
          <p>{m.other_context}</p>
        </div>
      )}
    </section>
  );
}
