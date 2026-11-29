import { useEffect, useRef, useState } from "react";
import {
  citationLabel,
  citationNumber,
  sourceName,
  evidenceLocation,
  isPdfEvidence,
  citationDocumentKey,
  sourceUrl,
} from "./citations";
import type { Evidence, RunDetail } from "./types";
import { Dialog, ErrorBanner, Icon } from "./ui";
import { MarkdownPassage } from "./MarkdownPassage";
import { PdfPagePreview } from "./PdfPagePreview";

export function EvidenceViewer({
  run,
  evidence,
  quote,
  wholeDocument = false,
  highlightedPassages,
  close,
}: {
  run: RunDetail;
  evidence: Evidence;
  quote?: string;
  wholeDocument?: boolean;
  highlightedPassages?: string[];
  close: () => void;
}) {
  const sourceRef = useRef<HTMLDivElement>(null);
  const [imageUnavailable, setImageUnavailable] = useState(false);
  const metadata = evidence.kind === "metadata";
  const filename = evidence.filename?.toLowerCase() ?? "";
  const image =
    evidence.kind === "image" || /\.(png|jpe?g|webp|tiff?|bmp)$/.test(filename);
  const pdf = isPdfEvidence(evidence);
  const source = sourceUrl(run.id, evidence.source_id);
  const withOriginal = Boolean(evidence.filename && (image || pdf));
  const [page, setPage] = useState(wholeDocument ? 1 : (evidence.page ?? 1));
  const highlights =
    !wholeDocument && page === evidence.page
      ? (highlightedPassages ?? [evidence.id])
      : [];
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
      source?.querySelector("mark") ??
      source?.querySelector('[data-selected-source="true"]');
    target?.scrollIntoView({ block: "center" });
  }, [evidence.id, quote, wholeDocument]);
  return (
    <Dialog
      title={
        wholeDocument
          ? "Source document"
          : metadata
            ? evidenceLocation(evidence, run)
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
          {withOriginal && (
            <a
              className="button secondary"
              href={`${source}${pdf ? `#page=${page}` : ""}`}
              target={originalTarget}
            >
              <Icon name="external" size={13} />
              Open original
            </a>
          )}
          <button className="button primary" onClick={close}>
            <Icon name="check" size={13} />
            Back to review
          </button>
        </>
      }
    >
      {withOriginal ? (
        <div
          className={
            pdf ? "evidence-original pdf-original" : "evidence-original"
          }
        >
          {image ? (
            imageUnavailable ? (
              <ErrorBanner message="The original image couldn’t be displayed. Use Open original to inspect the file." />
            ) : (
              <img
                src={source}
                alt={evidence.source_name}
                onError={() => setImageUnavailable(true)}
              />
            )
          ) : (
            <PdfPagePreview
              source={source}
              filename={evidence.source_name}
              page={page}
              highlights={highlights}
              onPageChange={setPage}
            />
          )}
        </div>
      ) : (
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
                >
                  <h3>{evidenceLocation(part, run)}</h3>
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
      )}
    </Dialog>
  );
}
