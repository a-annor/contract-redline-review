"""Draft a cited Sales update from an already validated review position."""
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from .. import model_client
from ..config import Settings
from ..models import Citation, CitedFinding, ClauseAssessment, Evidence, NonBlankText, ProcessingIssue, SummaryOutput

from . import load_instructions


class SummaryClause(BaseModel):
    clause_ref: str
    assessment: ClauseAssessment


class SummaryInput(BaseModel):
    merchant: dict[str, Any]
    next_step: str | None
    clauses: list[SummaryClause]
    escalations: list[dict] = Field(default_factory=list)
    issues: list[ProcessingIssue] = Field(default_factory=list)
    allowed_evidence_ids: list[str]
    evidence: list[Evidence]


class SummaryCitationSelection(BaseModel):
    evidence_id: NonBlankText


class SummaryFindingSelection(BaseModel):
    text: NonBlankText
    citations: list[SummaryCitationSelection]


class SummarySelection(BaseModel):
    findings: list[SummaryFindingSelection]


def draft_sales_update(settings: Settings, inputs: SummaryInput, *, feedback: str | None = None) -> tuple[SummaryOutput, dict]:
    """Return checked wording and usage; do not change user edits or send messages."""
    payload = inputs.model_dump(mode='json', exclude={
        'evidence': True,
        'clauses': {'__all__': {'assessment': {
            'citations': {'__all__': {'quote'}},
            'rationale_citations': {'__all__': {'quote'}},
            'recommendation_reason': True,
            'cross_document_flags': {'__all__': {'citations': {'__all__': {'quote'}}}},
            'uncertainty': {'__all__': {'citations': {'__all__': {'quote'}}}},
        }}},
    })
    sources = {entry.id: entry for entry in inputs.evidence
               if entry.id in inputs.allowed_evidence_ids and entry.text.strip()}
    payload['evidence'] = [entry.model_dump(include={'id', 'source_name', 'locator', 'text', 'kind'})
                           for entry in sources.values()]
    if feedback:
        payload['validation_feedback'] = feedback
    body, trace = model_client.generate(
        settings, instructions=load_instructions('sales-summary'),
        payload=payload,
        schema=SummarySelection.model_json_schema(), task='summary')
    try:
        selection = SummarySelection.model_validate(body)
    except ValidationError:
        raise model_client.ModelError(
            'Summary output needs correction. Return findings, each with text and citations containing supplied evidence_id values.',
            'review_required') from None
    if not 3 <= len(selection.findings) <= 5:
        raise model_client.ModelError(
            'Summary must contain three to five sentences, with one sentence per finding.', 'review_required')
    findings = []
    for finding in selection.findings:
        refs = list(dict.fromkeys(citation.evidence_id for citation in finding.citations))
        if not refs:
            raise model_client.ModelError('Each summary sentence needs supporting citations.', 'review_required')
        if any(ref not in sources for ref in refs):
            raise model_client.ModelError(
                'The Sales update must cite readable evidence from the validated review. Review and retry.', 'review_required')
        findings.append(CitedFinding(text=finding.text, citations=[
            Citation(evidence_id=ref, quote=sources[ref].text) for ref in refs]))
    return SummaryOutput(
        text=' '.join(finding.text for finding in findings), findings=findings,
        evidence_ids=list(dict.fromkeys(c.evidence_id for finding in findings for c in finding.citations)),
    ), trace
