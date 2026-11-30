"""Draft a cited Sales update from an already validated review position."""
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from .. import model_client
from ..config import Settings
from ..models import ClauseAssessment, ProcessingIssue, SummaryOutput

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


def draft_sales_update(settings: Settings, inputs: SummaryInput, *, feedback: str | None = None) -> tuple[SummaryOutput, dict]:
    """Return checked wording and usage; do not change user edits or send messages."""
    payload = inputs.model_dump(mode='json', exclude={
        'clauses': {'__all__': {'assessment': {
            'citations': {'__all__': {'quote'}},
            'rationale_citations': {'__all__': {'quote'}},
            'cross_document_flags': {'__all__': {'citations': {'__all__': {'quote'}}}},
            'uncertainty': {'__all__': {'citations': {'__all__': {'quote'}}}},
        }}},
    })
    if feedback:
        payload['validation_feedback'] = feedback
    body, trace = model_client.generate(
        settings, instructions=load_instructions('sales-summary'),
        payload=payload,
        schema=SummaryOutput.model_json_schema(), task='summary')
    try:
        summary = SummaryOutput.model_validate(body)
    except ValidationError:
        raise model_client.ModelError(
            'Summary output needs correction. Return text as a string and evidence_ids as a list of supplied passage IDs.',
            'review_required') from None
    if not summary.evidence_ids:
        raise model_client.ModelError(
            'The Sales update needs supporting citations. Edit the update or retry.', 'review_required')
    if not set(summary.evidence_ids).issubset(inputs.allowed_evidence_ids):
        raise model_client.ModelError(
            'The Sales update must cite evidence from the validated review. Review and retry.', 'review_required')
    sentences = [part for part in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', summary.text.strip()) if part]
    if not 3 <= len(sentences) <= 5:
        raise model_client.ModelError(
            'Summary must contain three to five sentences. Edit the summary to complete review.', 'review_required')
    summary.evidence_ids = list(dict.fromkeys(summary.evidence_ids))
    return summary, trace
