export type Recommendation = "accept" | "counter" | "escalate" | "reject";
export type NextStep = "ready_to_sign" | "negotiate" | "escalate" | null;
export type ReviewDecisionAction = NonNullable<NextStep>;
export interface ReviewDecision {
  action: ReviewDecisionAction;
  reason: string | null;
  actor_id: string;
  version: number;
}
export interface Actor {
  id: string;
  name: string;
  role: string;
}
export interface Config {
  provider?: string;
  model: string;
  configured: boolean;
  actors: Actor[];
}
export interface DocumentInput {
  document_id: string;
  filename: string;
  type: string;
  description: string;
  bucket?:
    | "redlines"
    | "deal_details"
    | "cover_note"
    | "supporting"
    | "other"
    | null;
  role?: "markup" | "supporting" | null;
}
export interface TrackerRedline {
  redline_id: string;
  clause_ref: string;
  clause_title: string;
  original_text: string;
  proposed_text: string;
}
export interface MatterInput {
  metadata_source?: string;
  matter_id: string;
  merchant: Record<string, unknown>;
  deal: Record<string, unknown>;
  received_date: string;
  merchant_counsel: Record<string, unknown>;
  cover_note: string;
  redlines: TrackerRedline[];
  documents: DocumentInput[];
  other_context: string;
}
export interface Progress {
  confirmed: number;
  total: number;
  viewed: number;
  required: number;
}
export type MatterStatus =
  | "processing"
  | "ready_for_review"
  | "failed"
  | "in_progress"
  | "escalated"
  | "returned"
  | "negotiated"
  | "signed";
export interface Run {
  version: number;
  updated_at?: string;
  archived: boolean;
  matter_status: MatterStatus;
  id: string;
  title: string;
  merchant_name: string;
  target_signature: string;
  status: string;
  stage: string;
  next_step: NextStep;
  reviewed: boolean;
  escalated: boolean;
  required_roles: string[];
  progress: Progress;
  created_at: string;
  error?: string | null;
}
export interface Evidence {
  id: string;
  source_id: string;
  source_name: string;
  locator: string;
  text: string;
  kind: string;
  source_hash: string;
  filename?: string | null;
  page?: number | null;
  extraction_method: string;
}
export interface Revision {
  type: string;
  text: string;
  revision_id: string;
  author: string;
  date: string;
}
export interface Amendment {
  id: string;
  clause_ref: string;
  clause_title: string;
  original_text: string;
  proposed_text: string;
  evidence_ids: string[];
  tracker_ids: string[];
  revisions: Revision[];
  discrepancies: string[];
}
export interface Citation {
  evidence_id: string;
  quote: string;
}
export interface Condition {
  description: string;
  met: boolean | null;
  evidence_ids: string[];
}
export interface CitedFinding {
  text: string;
  citations: Citation[];
}
export interface Assessment {
  amendment_id: string;
  actual_change: string;
  materiality: "high" | "medium" | "low";
  classification:
    | "within_standard"
    | "within_fallback"
    | "outside_playbook"
    | "non_negotiable"
    | null;
  recommendation: Recommendation | null;
  rationale: string;
  rationale_citations?: Citation[] | null;
  policy_refs: string[];
  citations: Citation[];
  conditions: Condition[];
  counter_language?: string | null;
  fallback_id?: string | null;
  approval_roles: string[];
  cross_document_flags: (CitedFinding | string)[];
  dependent_clauses: string[];
  uncertainty: (CitedFinding | string)[];
  hard_line: boolean;
}
export interface Clause {
  amendment: Amendment;
  assessment: Assessment;
  original_assessment: Assessment;
  confirmed: boolean;
  version: number;
  required_evidence_ids: string[];
  required_document_keys: string[];
  effective_action?: Recommendation | null;
  conditional_approval_roles?: string[];
}
export interface ProcessingIssue {
  id: string;
  source_id: string;
  message: string;
  blocking: boolean;
  disposition?: string | null;
  owner?: string | null;
}
export interface DocumentManifest {
  id: string;
  filename: string;
  type: string;
  status: string;
  source_hash: string;
  detail: string;
}
export interface Decision {
  decision: string;
  reason: string;
  actor_id: string;
  at: string;
}
export interface EscalationClause {
  rationale: string;
  counsel_comment?: string;
  citations: Citation[];
  assessment: Assessment;
  source_versions: Record<string, string>;
  amendment_id: string;
  clause_ref: string;
  terms: string;
  roles: string[];
  decisions: Record<string, Decision>;
}
export interface Escalation {
  id: string;
  version: number;
  submitted_by: string;
  clauses: EscalationClause[];
  stale: boolean;
  review_decision?: ReviewDecision | null;
}
export interface Event {
  id: string;
  at: string;
  actor_id: string;
  action: string;
  detail: unknown;
  version: number;
}
export interface Fact {
  name: string;
  value: string;
  citations: Citation[];
}
export interface CoverNoteFinding {
  text: string;
  citations: Citation[];
}
export interface RunDetail extends Run {
  next_step_reason: string;
  ai_recommendation: {
    action: ReviewDecisionAction | null;
    reason: string;
  } | null;
  review_decision?: ReviewDecision | null;
  facts?: Fact[];
  version: number;
  matter: MatterInput;
  amendments: Amendment[];
  assessment_draft?: {
    version: number;
    output: {
      clauses: Assessment[];
      cover_note_assessment: string;
      cover_note_citations?: Citation[];
      cover_note_findings?: CoverNoteFinding[];
    };
    errors: string[];
  };
  validation_errors?: string[] | null;
  evidence: Evidence[];
  documents: DocumentManifest[];
  issues: ProcessingIssue[];
  clauses: Clause[];
  viewed_evidence_ids: string[];
  role_evidence_views?: Record<string, string[]>;
  opened_document_keys: string[];
  role_opened_document_keys: Record<string, string[]>;
  document_covered_evidence_ids: string[];
  role_document_covered_evidence_ids: Record<string, string[]>;
  document_progress: { opened: number; total: number; available: boolean };
  summary: {
    text: string;
    evidence_ids: string[];
    findings?: CitedFinding[];
    edited: boolean;
    stale: boolean;
    accepted?: boolean;
    accepted_next_step?: ReviewDecisionAction | null;
    ai_draft?: {
      text: string;
      evidence_ids: string[];
      findings?: CitedFinding[];
    };
  };
  cover_note_assessment: string;
  cover_note_citations: Citation[];
  cover_note_findings?: CoverNoteFinding[];
  escalations: Escalation[];
  events: Event[];
  blockers: string[];
  review_blockers: string[];
  can_complete: boolean;
  review_complete: boolean;
  can_submit: boolean;
}
