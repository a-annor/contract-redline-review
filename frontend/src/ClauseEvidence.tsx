import {
  citationDocumentKey,
  citationLabel,
  citationNumber,
  evidenceLocation,
  isPdfEvidence,
  sourceName,
} from "./citations";
import type { ShowEvidence } from "./citations";
import type {
  Amendment,
  Assessment,
  CitedFinding,
  Evidence,
  RunDetail,
} from "./types";
import { Icon } from "./ui";
import "./citations.css";

export function CitedParagraphs({
  run,
  findings,
  showEvidence,
}: {
  run: RunDetail;
  findings: CitedFinding[];
  showEvidence: ShowEvidence;
}) {
  return findings.map((finding, index) => (
    <p className="clause-text" key={index}>
      {finding.text}
      <InlineCitations
        run={run}
        citations={finding.citations}
        showEvidence={showEvidence}
      />
    </p>
  ));
}

export function InlineCitations({
  run,
  citations,
  showEvidence,
}: {
  run: RunDetail;
  citations: { evidence_id: string; quote?: string }[];
  showEvidence: ShowEvidence;
}) {
  const sources = new Map<
    string,
    { evidence: Evidence; quote?: string; passages: Set<string> }
  >();
  for (const citation of citations) {
    const evidence = run.evidence.find(
      (item) => item.id === citation.evidence_id,
    );
    if (!evidence) continue;
    const location = evidenceLocation(evidence, run);
    const key = `${citationDocumentKey(evidence)}:${location}`;
    const source = sources.get(key);
    if (source) {
      source.passages.add(evidence.id);
    } else {
      sources.set(key, {
        evidence,
        quote: citation.quote,
        passages: new Set([evidence.id]),
      });
    }
  }
  return [...sources].map(([key, { evidence, quote, passages }]) => (
    <button
      key={key}
      type="button"
      className="inline-citation"
      aria-label={citationLabel(run, evidence.id)}
      title={citationLabel(run, evidence.id)}
      onClick={() =>
        showEvidence(
          evidence.id,
          quote,
          false,
          isPdfEvidence(evidence) ? [...passages] : undefined,
        )
      }
    >
      {citationLabel(run, evidence.id)}
    </button>
  ));
}

export function ClauseEvidence({
  run,
  amendment,
  assessment,
  requiredEvidenceIds = [],
  documentCoveredEvidenceIds,
  showEvidence,
}: {
  run: RunDetail;
  amendment: Amendment;
  assessment?: Assessment;
  requiredEvidenceIds?: string[];
  documentCoveredEvidenceIds?: string[];
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
}) {
  const citations = assessment?.citations ?? [];
  const ids = [
    ...amendment.evidence_ids,
    ...citations.map((citation) => citation.evidence_id),
    ...(assessment?.conditions.flatMap((condition) => condition.evidence_ids) ??
      []),
    ...requiredEvidenceIds,
  ];
  return (
    <EvidenceDocuments
      run={run}
      evidenceIds={ids}
      documentCoveredEvidenceIds={documentCoveredEvidenceIds}
      emptyMessage="No source documents are available for this clause."
      showEvidence={showEvidence}
    />
  );
}

export function EvidenceDocuments({
  run,
  evidenceIds,
  documentCoveredEvidenceIds,
  emptyMessage = "No source documents are available.",
  showEvidence,
}: {
  run: RunDetail;
  evidenceIds: string[];
  documentCoveredEvidenceIds?: string[];
  emptyMessage?: string;
  showEvidence: (id: string, quote?: string, wholeDocument?: boolean) => void;
}) {
  const ids = new Set(evidenceIds);
  const sources = run.evidence.filter((item) => ids.has(item.id));
  const documents = new Map<string, Evidence[]>();
  for (const evidence of sources) {
    const key = citationDocumentKey(evidence);
    const passages = documents.get(key);
    if (passages) passages.push(evidence);
    else documents.set(key, [evidence]);
  }
  const missing = ids.size - sources.length;
  const total = documents.size + missing;
  const opened = [...documents.values()].filter((passages) =>
    passages.every((passage) =>
      documentCoveredEvidenceIds?.includes(passage.id),
    ),
  ).length;

  return (
    <details className="panel clause-evidence">
      <summary className="disclosure-heading">
        <span>Evidence</span>
        {documentCoveredEvidenceIds && total > 0 && (
          <span className="clause-evidence-progress">
            {opened} of {total} documents opened
          </span>
        )}
        <Icon name="arrow" size={16} />
      </summary>
      {[...documents].map(([key, [source]]) => (
        <div className="clause-evidence-source" key={key}>
          <button
            type="button"
            className="document-citation"
            onClick={() => showEvidence(source.id, undefined, true)}
          >
            [{citationNumber(run, source)}] {sourceName(source, run)}
          </button>
        </div>
      ))}
      {(missing > 0 || documents.size === 0) && (
        <p className="clause-evidence-source source-note">
          {documents.size === 0
            ? emptyMessage
            : "Some cited sources are unavailable."}
        </p>
      )}
    </details>
  );
}
