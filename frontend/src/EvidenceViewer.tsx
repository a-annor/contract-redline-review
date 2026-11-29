import { useEffect, useRef, useState } from "react";
import {
  citationLabel,
  citationNumber,
  sourceName,
  evidenceLocation,
  citationDocumentKey,
} from "./citations";
import type { Evidence, RunDetail } from "./types";
import { Dialog, ErrorBanner, Icon, Pill } from "./ui";
import { MarkdownPassage } from "./MarkdownPassage";

export function EvidenceViewer({
  run,
  evidence,
  quote,
  wholeDocument = false,
  close,
}: {
  run: RunDetail;
  evidence: Evidence;
  quote?: string;
  wholeDocument?: boolean;
  close: () => void;
}) {
  const sourceRef = useRef<HTMLDivElement>(null);
  const [imageUnavailable, setImageUnavailable] = useState(false);
  const metadata = evidence.kind === "metadata";
  const filename = evidence.filename?.toLowerCase() ?? "";
  const image =
    evidence.kind === "image" || /\.(png|jpe?g|webp|tiff?|bmp)$/.test(filename);
  const pdf = evidence.kind === "pdf" || filename.endsWith(".pdf");
  const source = `/api/runs/${encodeURIComponent(run.id)}/sources/${encodeURIComponent(evidence.source_id)}`;
  const withOriginal = Boolean(evidence.filename && (image || pdf));
  // Keep every known locator, including multiple passages from one source ID.
  const documentParts = run.evidence.filter(
    (item) => citationDocumentKey(item) === citationDocumentKey(evidence),
  );
  const originalTarget = `verity-source-${encodeURIComponent(run.id)}-${encodeURIComponent(evidence.source_id)}`;
  useEffect(() => setImageUnavailable(false), [source]);
  const markdown =
    ["policy", "baseline"].includes(evidence.kind) ||
    /\.md$/i.test(evidence.source_name) ||
    filename.endsWith(".md");
  // Extraction may preserve line breaks where the cited quote has spaces.
  // Highlight the matching source text itself, never a model-supplied replacement.
  const pattern = quote
    ?.trim()
    .split(/\s+/)
    .map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("\\s+");
  useEffect(() => {
    // Keep the original document context, then move to the actual cited field or quote.
    const source = sourceRef.current;
    const target =
      source?.querySelector("mark, .source-highlight") ??
      source?.querySelector('[data-selected-source="true"]');
    target?.scrollIntoView({ block: "center" });
  }, [evidence.id, quote, wholeDocument]);
  return (
    <Dialog
      title={
        wholeDocument
          ? "Source document"
          : metadata
            ? evidenceLocation(evidence)
            : "Source evidence"
      }
      subtitle={
        metadata || wholeDocument
          ? `[${citationNumber(run, evidence)}] ${sourceName(evidence, run)}`
          : citationLabel(run, evidence.id)
      }
      close={close}
      wide={withOriginal}
      footer={
        <>
          {evidence.filename && (
            <a
              className="button secondary"
              href={`${source}${pdf && evidence.page ? `#page=${evidence.page}` : ""}`}
              target={originalTarget}
            >
              <Icon name={pdf || image ? "external" : "download"} size={13} />
              {pdf || image ? "Open original" : "Download original DOCX"}
            </a>
          )}
          <button className="button primary" onClick={close}>
            <Icon name="check" size={13} />
            Back to review
          </button>
        </>
      }
    >
      {!metadata && !wholeDocument && (
        <div className="evidence-head-info" style={{ marginBottom: 18 }}>
          <Pill value="reviewed">Source passage</Pill>
          <span className="code-locator">{evidenceLocation(evidence)}</span>
        </div>
      )}
      <div className={withOriginal ? "evidence-split" : ""}>
        {withOriginal && (
          <div>
            <div className="evidence-label">Original source</div>
            <div className="evidence-original">
              {image ? (
                imageUnavailable ? (
                  <ErrorBanner message="The original image couldn’t be displayed. Use Open original to inspect the file." />
                ) : (
                  <img
                    src={source}
                    alt={`${evidence.source_name}, ${evidence.locator}`}
                    onError={() => setImageUnavailable(true)}
                  />
                )
              ) : (
                <iframe
                  title={`Original ${evidence.source_name}`}
                  src={`${source}#page=${evidence.page ?? 1}`}
                />
              )}
            </div>
          </div>
        )}
        <div>
          {!metadata && !wholeDocument && (
            <div className="evidence-label">
              {evidence.extraction_method.toLowerCase().includes("ocr") || image
                ? "OCR-derived document passages: verify against original"
                : "Extracted document passages"}
            </div>
          )}
          <div ref={sourceRef} className="evidence-source">
            <div className="record-fields">
              {documentParts.map((part) => {
                const selected = !wholeDocument && part.id === evidence.id;
                const selectedQuote = selected ? quote : undefined;
                const match =
                  selected && pattern
                    ? new RegExp(pattern, "i").exec(part.text)
                    : null;
                return (
                  <section
                    key={part.id}
                    data-selected-source={selected || undefined}
                    className={
                      selected && !quote ? "source-highlight" : undefined
                    }
                  >
                    <h3>{evidenceLocation(part)}</h3>
                    {markdown ? (
                      <MarkdownPassage text={part.text} quote={selectedQuote} />
                    ) : (
                      <p>
                        {match ? (
                          <>
                            {part.text.slice(0, match.index)}
                            <mark>{match[0]}</mark>
                            {part.text.slice(match.index + match[0].length)}
                          </>
                        ) : (
                          part.text
                        )}
                      </p>
                    )}
                  </section>
                );
              })}
            </div>
          </div>
          <p className="citation-help">
            Available extracted passages are shown here. Check the original for
            any missing content.
          </p>
        </div>
      </div>
    </Dialog>
  );
}
