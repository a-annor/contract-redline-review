"""Shared contracts for evidence, model output and the review workflow."""
from __future__ import annotations

from typing import Annotated, Any, Literal
from pydantic import BaseModel, Field, ConfigDict, StringConstraints, model_validator

NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ReviewComment = Annotated[NonBlankText, Field(max_length=2000)]

Classification = Literal['within_standard', 'within_fallback', 'outside_playbook', 'non_negotiable']
Action = Literal['accept', 'counter', 'escalate', 'reject']
InputBucket = Literal['redlines', 'deal_details', 'cover_note', 'supporting', 'other']

class DocumentInput(BaseModel):
    document_id: str
    filename: str
    type: str
    description: str = ''
    role: Literal['markup', 'supporting'] | None = None
    bucket: InputBucket | None = None

class TrackerRedline(BaseModel):
    redline_id: str
    clause_ref: str
    clause_title: str = ''
    original_text: str
    proposed_text: str

class MatterInput(BaseModel):
    metadata_source: str = 'Supplied matter record'
    matter_id: str
    merchant: dict[str, Any]
    deal: dict[str, Any]
    received_date: str = ''
    merchant_counsel: dict[str, Any] = Field(default_factory=dict)
    cover_note: str = ''
    redlines: list[TrackerRedline] = Field(default_factory=list)
    documents: list[DocumentInput] = Field(default_factory=list)
    other_context: str = ''

    @model_validator(mode='after')
    def distinct_document_references(self):
        ids = [document.document_id for document in self.documents]
        reserved = {'metadata', 'tracker', 'cover_note', 'other_context', 'policy', 'baseline'}
        if len(ids) != len(set(ids)) or any(not value.strip() for value in ids):
            raise ValueError('Each document needs a distinct, nonempty reference.')
        if reserved.intersection(ids):
            raise ValueError('Document references must be distinct from the built-in review sources.')
        return self

class Evidence(BaseModel):
    id: str
    source_id: str
    source_name: str
    locator: str
    text: str
    kind: str  # metadata, tracker, docx, pdf, image, policy, baseline, context
    source_hash: str = ''
    filename: str | None = None  # input-root-relative; never an arbitrary server path
    page: int | None = None
    # Docling coordinates in left, top, right, bottom order, in page units.
    bbox: list[float] | None = None
    bbox_origin: Literal['BOTTOMLEFT', 'TOPLEFT'] | None = None
    extraction_method: str = 'native'
    section_heading: bool = False

class Revision(BaseModel):
    type: str
    text: str
    revision_id: str = ''
    author: str = ''
    date: str = ''

class Amendment(BaseModel):
    id: str
    clause_ref: str
    clause_title: str = ''
    original_text: str
    proposed_text: str
    evidence_ids: list[str] = Field(default_factory=list)
    tracker_ids: list[str] = Field(default_factory=list)
    revisions: list[Revision] = Field(default_factory=list)
    discrepancies: list[str] = Field(default_factory=list)

class ProcessingIssue(BaseModel):
    id: str
    source_id: str
    message: str
    blocking: bool = True
    disposition: str | None = None
    owner: str | None = None

class DocumentManifest(BaseModel):
    id: str
    filename: str
    type: str
    status: str
    source_hash: str = ''
    detail: str = ''

class ExtractionResult(BaseModel):
    amendments: list[Amendment] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    issues: list[ProcessingIssue] = Field(default_factory=list)
    documents: list[DocumentManifest] = Field(default_factory=list)

class Citation(BaseModel):
    evidence_id: str
    quote: str = Field(min_length=1)

class CitedFinding(BaseModel):
    text: NonBlankText
    citations: list[Citation] = Field(default_factory=list)

class Condition(BaseModel):
    description: str
    met: bool | None
    evidence_ids: list[str] = Field(default_factory=list)
    prior_concession_check: Literal['same_group', 'in_force', 'same_or_narrower_scope'] | None = None

class ClauseAssessment(BaseModel):
    amendment_id: str
    actual_change: str
    materiality: Literal['high', 'medium', 'low']
    classification: Classification | None
    recommendation: Action | None
    rationale: str
    # None identifies older saved reviews with clause-wide attribution only.
    rationale_citations: list[Citation] | None = None
    policy_refs: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    conditions: list[Condition] = Field(default_factory=list)
    counter_language: str | None = None
    approval_roles: list[str] = Field(default_factory=list)
    # Plain strings remain readable in saved reviews created before per-finding citations.
    cross_document_flags: list[CitedFinding | str] = Field(default_factory=list)
    dependent_clauses: list[str] = Field(default_factory=list)
    uncertainty: list[CitedFinding | str] = Field(default_factory=list)
    hard_line: bool = False
    # Name the relied-on fallback for acceptance or escalation; G4 for precedent.
    fallback_id: str | None = None

class Fact(BaseModel):
    name: str
    value: str
    citations: list[Citation] = Field(default_factory=list)

class CoverNoteFinding(BaseModel):
    text: NonBlankText
    citations: list[Citation]

class AssessmentOutput(BaseModel):
    clauses: list[ClauseAssessment]
    facts: list[Fact] = Field(default_factory=list)
    cover_note_assessment: str
    cover_note_citations: list[Citation] = Field(default_factory=list)
    cover_note_findings: list[CoverNoteFinding] = Field(default_factory=list)

class SummaryOutput(BaseModel):
    text: str
    evidence_ids: list[str] = Field(default_factory=list)
    findings: list[CitedFinding] = Field(default_factory=list)

class CreateRun(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    matter_id: str | None = None
    matter: MatterInput | None = None
    actor_id: str = 'counsel-demo'
    current_date: str | None = None

class ClauseUpdate(BaseModel):
    expected_version: int
    actor_id: str = 'counsel-demo'
    recommendation: Action
    rationale: NonBlankText
    counter_language: str | None = None
    approval_roles: list[str] = Field(default_factory=list)

class ReviewAction(BaseModel):
    expected_version: int
    actor_id: str = 'counsel-demo'

class EvidenceView(ReviewAction):
    whole_document: bool = False

class EscalationSubmission(ReviewAction):
    escalation_comments: dict[str, ReviewComment] | None = None

class ReviewCompletion(EscalationSubmission):
    action: Literal['negotiate', 'escalate', 'ready_to_sign']
    reason: ReviewComment | None = None
    summary_text: NonBlankText | None = None
    expected_summary_text: NonBlankText | None = None
    submit_escalation: bool = False

class SummaryUpdate(ReviewAction):
    text: NonBlankText
    next_step: Literal['negotiate', 'escalate', 'ready_to_sign'] | None = None
    expected_sign_off_count: int | None = Field(default=None, ge=0)

class LifecycleUpdate(ReviewAction):
    status: Literal['negotiated', 'signed']

class IssueDisposition(ReviewAction):
    reason: NonBlankText
    owner: NonBlankText

class EscalationDecision(BaseModel):
    amendment_id: str
    actor_id: str
    decision: Literal['approve', 'decline', 'return']
    reason: Annotated[NonBlankText, Field(max_length=2000)]
