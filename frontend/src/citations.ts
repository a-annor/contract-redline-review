import type { Evidence, RunDetail } from "./types";
import "./citations.css";

export type ShowEvidence = (
  id: string,
  quote?: string,
  wholeDocument?: boolean,
  highlightedPassages?: string[],
) => void;

export function isPdfEvidence({ kind, filename }: Evidence): boolean {
  return (
    kind === "pdf" || kind === "pdf_scanned" || /\.pdf$/i.test(filename ?? "")
  );
}

export function citationDocumentKey(evidence: Evidence): string {
  return evidence.kind === "metadata" ||
    evidence.kind === "tracker" ||
    evidence.source_id === "cover_note"
    ? "record:input"
    : `document:${evidence.source_id}`;
}

/** Number documents by their first evidence appearance, not individual passages. */
export function citationNumber(run: RunDetail, evidence: Evidence): number {
  const sources = [...new Set(run.evidence.map(citationDocumentKey))];
  return sources.indexOf(citationDocumentKey(evidence)) + 1;
}

const genericRecordNames = new Set([
  "Matter metadata",
  "Supplied matter record",
  "Supplied matter details",
  "Merchant counsel cover note",
  "Transcribed redline tracker",
]);
function genericRecordName(name: string): boolean {
  return (
    genericRecordNames.has(name) ||
    name.startsWith("Supplied matter record:") ||
    name.startsWith("matters.json:")
  );
}

export function sourceName(evidence: Evidence, run?: RunDetail): string {
  if (evidence.kind === "policy") return "Negotiation playbook";
  if (evidence.kind === "baseline") return "Standard MSA";
  if (citationDocumentKey(evidence) === "record:input") {
    const origin = run?.matter.metadata_source;
    if (origin && !genericRecordName(origin)) return origin;
    if (evidence.source_name && !genericRecordName(evidence.source_name))
      return evidence.source_name;
    return "Deal registry";
  }
  return evidence.source_name;
}

const fieldLabels: Record<string, string> = {
  matter_id: "Matter ID",
  received_date: "Received date",
  "merchant.legal_name": "Merchant",
  "merchant.group": "Merchant group",
  "merchant.segment": "Segment",
  "merchant.mcc": "MCC",
  "merchant.mcc_description": "MCC description",
  "merchant.region": "Region",
  "merchant.risk_tier": "Risk tier",
  "deal.halden_entity": "Contracting entity",
  "deal.estimated_annual_volume_eur": "Estimated annual volume",
  "deal.estimated_annual_fees_eur": "Estimated annual fees",
  "deal.deal_stage": "Deal stage",
  "deal.target_signature_date": "Target signature",
  "deal.account_executive": "Account executive",
  "deal.order_form_status": "Order form",
  "deal.msa_version": "MSA version",
  "merchant_counsel.firm": "Merchant counsel firm",
  "merchant_counsel.name": "Merchant counsel",
  cover_note: "Merchant counsel’s cover note",
  other_context: "Additional context",
  committed_annual_volume_eur: "Committed annual volume (EUR)",
  order_form_exists: "Order form available",
};

export function fieldLabel(path: string): string {
  return (
    fieldLabels[path] ??
    path
      .replaceAll("_", " ")
      .replaceAll(".", " · ")
      .replace(/^./, (value) => value.toUpperCase())
  );
}

const wordHeading = /^\s*(\d+)\.[ \t]+([^\r\n]+?)\s*$/;

export function evidenceLocation(evidence: Evidence, run: RunDetail): string {
  if (evidence.kind === "metadata" || evidence.source_id === "cover_note") {
    return fieldLabel(evidence.locator);
  }
  if (evidence.kind === "image") return "";
  const page = evidence.page ? `Page ${evidence.page}` : "";
  if (evidence.kind === "docx") {
    const headingAtCitation = wordHeading.exec(evidence.text);
    if (headingAtCitation)
      return `${headingAtCitation[1]}. ${headingAtCitation[2]}`;
    const clause = /^clause\s+(\d+(?:\.\d+)+(?:\([a-z0-9]+\))?)(?:,|$)/i.exec(
      evidence.locator,
    )?.[1];
    if (!clause) {
      return /^paragraph\s/i.test(evidence.locator)
        ? "Word document"
        : evidence.locator;
    }
    const section = clause.split(".")[0];
    const paragraph = Number(/\bparagraph (\d+)/i.exec(evidence.locator)?.[1]);
    // Match a heading in this Word source above the cited clause.
    const heading = run.evidence
      .filter(
        (item) =>
          item.source_id === evidence.source_id &&
          item.source_hash === evidence.source_hash &&
          Number(/\bparagraph (\d+)/i.exec(item.locator)?.[1]) < paragraph,
      )
      .map((item) => wordHeading.exec(item.text))
      .filter((item) => item?.[1] === section)
      .at(-1);
    return heading ? `Clause ${clause} · ${heading[2]}` : `Clause ${clause}`;
  }
  if (page && /^page\s+\d+$/i.test(evidence.locator)) return page;
  return [page, evidence.locator].filter(Boolean).join(" · ");
}

export function citationLabel(run: RunDetail, evidenceId: string): string {
  const evidence = run.evidence.find((item) => item.id === evidenceId);
  if (!evidence) return "Uncited";
  const location = evidenceLocation(evidence, run);
  const source = `[${citationNumber(run, evidence)}] ${sourceName(evidence, run)}`;
  return location ? `${source} · ${location}` : source;
}

export function inlineCitationLabel(
  run: RunDetail,
  evidence: Evidence,
): string {
  if (isPdfEvidence(evidence) || evidence.kind === "image") {
    return citationLabel(run, evidence.id);
  }
  const number = `[${citationNumber(run, evidence)}]`;
  const location = evidenceLocation(evidence, run);
  return location ? `${number}, ${location}` : number;
}

export function policyPassage(sources: Evidence[], rule: string) {
  return sources.find(
    (source) =>
      source.kind === "policy" &&
      (source.locator.startsWith(`${rule} `) ||
        source.text.split("\n").some((line) => line.startsWith(`**${rule} `))),
  );
}

export function sourceUrl(runId: string, sourceId: string) {
  return `/api/runs/${encodeURIComponent(runId)}/sources/${encodeURIComponent(sourceId)}`;
}
