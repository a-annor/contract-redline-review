import type { Evidence, RunDetail } from "./types";
import "./citations.css";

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

export function evidenceLocation(evidence: Evidence): string {
  return evidence.kind === "metadata" || evidence.source_id === "cover_note"
    ? fieldLabel(evidence.locator)
    : evidence.locator;
}

export function citationLabel(run: RunDetail, evidenceId: string): string {
  const evidence = run.evidence.find((item) => item.id === evidenceId);
  if (!evidence) return "Uncited";
  return `[${citationNumber(run, evidence)}] ${sourceName(evidence, run)} · ${evidenceLocation(evidence)}`;
}
