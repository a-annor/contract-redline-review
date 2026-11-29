import {
  citationLabel,
  citationNumber,
  citationDocumentKey,
  sourceName,
  fieldLabel,
} from "./citations";
import type { RunDetail } from "./types";
import { Icon, humanize } from "./ui";
import { dealDetails } from "./dealDetails";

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
  recordEvidenceView: (id: string) => Promise<void>;
  viewedEvidenceIds: string[];
}) {
  const m = run.matter;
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
      {m.cover_note && (
        <div className="context-section">
          <h3>Merchant counsel’s cover note</h3>
          <p className="cover-note">
            {m.cover_note}
            <MetadataCitation
              run={run}
              path="cover_note"
              showEvidence={showEvidence}
            />
          </p>
          {run.cover_note_assessment && (
            <div className="inline-alert" style={{ marginTop: 14 }}>
              <strong>Cover note assessment</strong>
              <p>{run.cover_note_assessment}</p>
              <div className="citations">
                {run.cover_note_citations.map((citation, index) => (
                  <button
                    className="citation"
                    key={`${citation.evidence_id}-${index}`}
                    onClick={() =>
                      showEvidence(citation.evidence_id, citation.quote)
                    }
                  >
                    <Icon name="file" size={12} />
                    {citationLabel(run, citation.evidence_id)}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
      {!!run.facts?.length && (
        <div className="context-section">
          <h3>Extracted details</h3>
          <div className="detail-grid">
            {run.facts.map((fact, index) => (
              <div className="detail-item" key={`${fact.name}-${index}`}>
                <small>{fieldLabel(fact.name)}</small>
                <p>{fact.value}</p>
                {fact.citations.length ? (
                  <div className="citations">
                    {fact.citations.map((citation, citationIndex) => (
                      <button
                        className="citation"
                        key={`${citation.evidence_id}-${citationIndex}`}
                        onClick={() =>
                          showEvidence(citation.evidence_id, citation.quote)
                        }
                      >
                        {citationLabel(run, citation.evidence_id)}
                      </button>
                    ))}
                  </div>
                ) : (
                  <span className="uncited">Uncited</span>
                )}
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
              return (
                <div className="doc-line" key={document.id}>
                  <div className="document-description">
                    <div className="document-title">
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
                        href={`/api/runs/${encodeURIComponent(run.id)}/sources/${encodeURIComponent(document.id)}`}
                        target={`verity-source-${encodeURIComponent(run.id)}-${encodeURIComponent(document.id)}`}
                        onClick={() => {
                          if (evidence) void recordEvidenceView(evidence.id);
                        }}
                        aria-label={`Open original ${document.filename}`}
                      >
                        <Icon name="external" size={13} />
                      </a>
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

function MetadataCitation({
  run,
  path,
  showEvidence,
}: {
  run: RunDetail;
  path: string;
  showEvidence: (id: string) => void;
}) {
  const evidence = run.evidence.find((item) =>
    path === "cover_note"
      ? item.source_id === "cover_note"
      : item.kind === "metadata" && item.locator === path,
  );
  if (!evidence) return <span className="uncited">Uncited</span>;
  return (
    <button
      className="inline-citation"
      title={citationLabel(run, evidence.id)}
      aria-label={`View ${citationLabel(run, evidence.id)}`}
      onClick={() => showEvidence(evidence.id)}
    >
      [{citationNumber(run, evidence)}]
    </button>
  );
}
