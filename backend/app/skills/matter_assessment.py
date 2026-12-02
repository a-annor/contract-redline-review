"""Assess a supplied matter without depending on a saved application run."""
from dataclasses import dataclass
import json
import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from .. import model_client
from ..config import Settings
from ..extractors.word import without_clause_label
from ..models import (Amendment, AssessmentOutput, ClauseAssessmentContent, Evidence, Fact,
                      MatterInput, NonBlankText, ProcessingIssue)
from ..policy import normalise, policy_catalog, validate_assessment

from . import load_instructions
from .attachment_sections import AttachmentFinding
from .retrieve_evidence import amendment_groups, select_evidence


class AssessmentInput(BaseModel):
    current_date: str
    matter: MatterInput
    amendments: list[Amendment]
    evidence: list[Evidence]
    issues: list[ProcessingIssue] = Field(default_factory=list)
    is_batch: bool = False
    reviewed_pdf_ids: set[str] = Field(default_factory=set)
    attachment_findings: list[AttachmentFinding] = Field(default_factory=list)


class AssessmentTooLarge(model_client.ModelError):
    """One connected amendment group cannot fit in the configured request."""

    def __init__(self, inputs: AssessmentInput):
        self.inputs = inputs
        clauses = ', '.join(dict.fromkeys(amendment.clause_ref for amendment in inputs.amendments))
        super().__init__(f'The evidence needed for clause(s) {clauses} exceeds the model’s input allowance.',
                         'needs_configuration')


@dataclass
class AssessmentAttempt:
    output: AssessmentOutput | None
    errors: list[str]
    trace: dict | None


class PassageSelection(BaseModel):
    evidence_id: NonBlankText


class FindingSelection(BaseModel):
    text: NonBlankText
    citations: list[PassageSelection] = Field(default_factory=list)


class RecommendationReasonSelection(FindingSelection):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240,
                                           pattern=r'^[^\r\n]+$')]
    citations: list[PassageSelection] = Field(min_length=1, max_length=4)


class ClauseSelection(ClauseAssessmentContent):
    recommendation_reason: RecommendationReasonSelection | None = None
    citations: list[PassageSelection] = Field(default_factory=list)
    rationale_citations: list[PassageSelection] = Field(default_factory=list, min_length=1)
    cross_document_flags: list[FindingSelection] = Field(default_factory=list)
    uncertainty: list[FindingSelection] = Field(default_factory=list)


class FactSelection(Fact):
    citations: list[PassageSelection] = Field(default_factory=list)


class AssessmentSelection(BaseModel):
    clauses: dict[str, ClauseSelection]
    facts: list[FactSelection] = Field(default_factory=list)

    @classmethod
    def response_schema(cls, amendments: list[Amendment]) -> dict:
        schema = cls.model_json_schema()
        properties = {amendment.id: {'$ref': '#/$defs/ClauseSelection'} for amendment in amendments}
        schema['properties']['clauses'] = {
            'type': 'object', 'properties': properties, 'required': list(properties), 'additionalProperties': False,
        }
        return schema


def attach_source_text(selection: AssessmentSelection, evidence: list[dict], aliases: dict[str, str],
                       amendments: list[dict]) -> tuple[AssessmentOutput, list[str]]:
    passages = {item['id']: item['text'] for item in evidence}
    amendment_sources = {amendment['id']: amendment['evidence_ids'] for amendment in amendments}
    # Policy rule IDs are choices in their own right. Resolve them to the
    # source headings, just as a selected evidence ID resolves to its passage.
    policy_passages = {
        a or b: item['id']
        for item in evidence if item['kind'] == 'policy'
        for a, b in re.findall(r'^### (PB-\d+)\b|^\*\*(G[1-9])\b', item['text'], re.M)
    }

    def resolve(ref):
        return aliases.get(ref.upper(), ref)

    data = selection.model_dump(mode='json')
    selections = data['clauses']
    data['clauses'] = [{**selections[amendment['id']], 'amendment_id': amendment['id']} for amendment in amendments]
    groups = [(clause, 'citations') for clause in data['clauses']]
    groups.extend((clause, 'rationale_citations') for clause in data['clauses'])
    for clause in data['clauses']:
        if reason := clause['recommendation_reason']:
            groups.append((reason, 'citations'))
        for finding in clause['cross_document_flags'] + clause['uncertainty']:
            groups.append((finding, 'citations'))
    groups.extend((fact, 'citations') for fact in data['facts'])
    errors = []
    for item, field in groups:
        citations = []
        ids = [resolve(ref['evidence_id']) for ref in item[field]]
        if 'amendment_id' in item and field == 'citations':
            ids = [eid for eid in amendment_sources.get(item['amendment_id'], []) if passages.get(eid, '').strip()] + ids
        if 'policy_refs' in item and field == 'citations':
            ids.extend(policy_passages[ref] for ref in item['policy_refs'] if ref in policy_passages)
            for condition in item['conditions']:
                condition['evidence_ids'] = list(dict.fromkeys(resolve(ref) for ref in condition['evidence_ids']))
        for evidence_id in dict.fromkeys(ids):
            text = passages.get(evidence_id)
            if not text or not text.strip():
                errors.append(f'Unknown or unreadable evidence ID {evidence_id}; select a supplied passage.')
                continue
            citations.append({'evidence_id': evidence_id, 'quote': text})
        item[field] = citations
    for clause in data['clauses']:
        # Finding sources also participate in clause review gates, summary
        # evidence and escalation snapshots.
        citations = {ref['evidence_id']: ref for ref in clause['citations']}
        citations.update((ref['evidence_id'], ref) for ref in clause['rationale_citations'])
        if reason := clause['recommendation_reason']:
            citations.update((ref['evidence_id'], ref) for ref in reason['citations'])
        for finding in clause['cross_document_flags'] + clause['uncertainty']:
            citations.update((ref['evidence_id'], ref) for ref in finding['citations'])
        clause['citations'] = list(citations.values())
    return AssessmentOutput.model_validate(data), errors


def _amendment_payload(amendment: dict, passages: dict) -> dict:
    result = {key: amendment[key] for key in ('id', 'clause_ref', 'clause_title', 'evidence_ids', 'discrepancies')}
    evidence = [passages[eid] for eid in amendment['evidence_ids'] if eid in passages]
    for version in ('original', 'proposed'):
        field = f'{version}_text'
        wording = amendment[field]
        excerpts = [item for item in evidence if item['locator'].endswith(f', {version}') and item['text'].strip()]
        if not excerpts and wording.strip():
            excerpts = [item for item in evidence if normalise(item['text']) == normalise(wording)][:1]
        if excerpts and normalise(wording) in {
                normalise('\n'.join(item['text'] for item in excerpts)),
                normalise('\n'.join(without_clause_label(item['text']) for item in excerpts))}:
            result[f'{version}_evidence_ids'] = [item['id'] for item in excerpts]
        else:
            result[field] = wording
    return result


def _passage_payload(item: dict, matter: dict) -> dict:
    passage = {key: item[key] for key in ('id', 'source_id', 'locator', 'kind', 'text')}
    if item['kind'] == 'metadata':
        value = matter
        for field in item['locator'].split('.'):
            if not isinstance(value, dict) or field not in value:
                return passage
            value = value[field]
        if item['text'] == (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)):
            del passage['text']
    return passage


def _assessment_payload(settings, inputs, feedback=None):
    context = inputs.model_dump(mode='json')
    evidence, retrieval_mode = select_evidence(context, settings.state_dir, reviewed_pdf_ids=inputs.reviewed_pdf_ids)
    if inputs.reviewed_pdf_ids:
        cited = {eid for finding in inputs.attachment_findings for eid in finding.evidence_ids}
        retained = {item['id'] for item in evidence} | cited
        evidence = [item for item in context['evidence'] if item['id'] in retained]
        retrieval_mode += ' with section review'
    catalog = policy_catalog(evidence)
    matter = inputs.matter.model_dump(mode='json', exclude={'redlines', 'cover_note', 'other_context'})
    passages = {item['id']: item for item in evidence}
    aliases = {item['id']: f'E{index}' for index, item in enumerate(evidence, 1)}
    amendments = [_amendment_payload(a, passages) for a in context['amendments']]
    for amendment in amendments:
        for key in ('evidence_ids', 'original_evidence_ids', 'proposed_evidence_ids'):
            if key in amendment:
                amendment[key] = [aliases.get(ref, ref) for ref in amendment[key]]
    payload = {
        'current_date': context['current_date'],
        'matter': matter,
        'actual_amendments': amendments,
        'source_names': {item['source_id']: item['source_name'] for item in evidence},
        'evidence': [{**_passage_payload(item, matter), 'id': aliases[item['id']]} for item in evidence],
        'processing_issues': context['issues'], 'fallback_catalog': sorted(catalog['fallbacks']),
        'policy_rule_ids': sorted(catalog['rules']),
        'roles': {code: name for code, name in catalog['roles'].items() if code != 'CC'},
        'validation_feedback': feedback or [],
    }
    if inputs.is_batch:
        payload['assessment_scope'] = 'batch'
    if inputs.reviewed_pdf_ids:
        payload['attachment_findings'] = [
            {'text': finding.text, 'policy_refs': finding.policy_refs,
             'evidence_ids': [aliases[eid] for eid in finding.evidence_ids]}
            for finding in inputs.attachment_findings
        ]
    return context, evidence, retrieval_mode, {alias: ref for ref, alias in aliases.items()}, payload


def plan_assessment_batches(settings: Settings, inputs: AssessmentInput) -> list[AssessmentInput]:
    """Fit requests within one input budget while preserving connected clauses."""
    allowance = model_client.assessment_allowance(settings)
    if allowance is None:
        return [inputs]
    instructions = load_instructions('matter-assessment')

    def size(candidate):
        *_, payload = _assessment_payload(settings, candidate)
        schema = AssessmentSelection.response_schema(candidate.amendments)
        return model_client.assessment_input_tokens(settings, instructions=instructions, payload=payload, schema=schema)

    full_size = size(inputs)
    if full_size <= allowance:
        return [inputs]

    groups = amendment_groups(inputs.model_dump(mode='json'))

    def batch(ids):
        return inputs.model_copy(update={
            'amendments': [amendment for amendment in inputs.amendments if amendment.id in ids],
            'is_batch': True,
        })

    plan, pending = [], set()
    for group in groups:
        candidate = pending | set(group)
        if pending and size(batch(candidate)) <= allowance:
            pending = candidate
            continue
        if pending:
            plan.append(batch(pending))
        pending = set(group)
        single = batch(pending)
        if size(single) > allowance:
            raise AssessmentTooLarge(single)
    if pending:
        plan.append(batch(pending))
    return plan


def combine_assessments(inputs: AssessmentInput, outputs: list[AssessmentOutput]) -> tuple[AssessmentOutput, list[str]]:
    """Combine disjoint clause reviews and recheck their shared facts and policy."""
    clauses = {clause.amendment_id: clause for output in outputs for clause in output.clauses}
    fact_values, facts = {}, {}
    errors = []
    for output in outputs:
        for fact in output.facts:
            fact_values.setdefault(fact.name, set()).add(fact.value)
            key = (fact.name, fact.value)
            previous = facts.get(key)
            citations = {c.evidence_id: c for c in (previous.citations if previous else []) + fact.citations}
            facts[key] = fact.model_copy(update={'citations': list(citations.values())})
    for name, values in fact_values.items():
        if len(values) > 1:
            errors.append(f'Separate clause reviews reported conflicting values for {name}.')
    combined = AssessmentOutput(
        clauses=[clauses[amendment.id] for amendment in inputs.amendments if amendment.id in clauses],
        facts=list(facts.values()),
    )
    errors.extend(validate_assessment(combined, inputs.model_dump(mode='json')))
    errors.extend(_attachment_coverage_errors(inputs, combined))
    return combined, list(dict.fromkeys(errors))


def _attachment_coverage_errors(inputs: AssessmentInput, output: AssessmentOutput) -> list[str]:
    cited = {citation.evidence_id for clause in output.clauses for citation in clause.citations}
    missing = {eid for finding in inputs.attachment_findings for eid in finding.evidence_ids} - cited
    if missing:
        return ['Address the attachment findings and cite their supplied passages.']
    return []


def resolve_scoped_fallbacks(output: AssessmentOutput, context: dict, evidence: list[dict]):
    """Resolve a cited rule when it explicitly names one fallback for this clause."""
    fallbacks = policy_catalog(evidence)['fallbacks']
    clauses = {item['id']: item['clause_ref'] for item in context['amendments']}
    for assessment in output.clauses:
        if (assessment.fallback_id or assessment.recommendation != 'accept'
                or assessment.classification != 'within_fallback' or len(assessment.policy_refs) != 1):
            continue
        rule, = assessment.policy_refs
        scope = fallbacks.get(rule, {}).get('clause_scope')
        clause_ref = clauses.get(assessment.amendment_id, '')
        if scope and (clause_ref == scope or clause_ref.startswith(scope + '.')):
            assessment.fallback_id = rule


def fit_validation_feedback(settings, payload, instructions, schema):
    feedback = payload['validation_feedback']
    allowance = model_client.assessment_allowance(settings) if feedback else None
    if allowance is None:
        return
    count = model_client.assessment_input_tokens(settings, instructions=instructions, payload=payload, schema=schema)
    if count <= allowance:
        return
    # Keep complete correction messages that fit the actual request.
    payload['validation_feedback'] = []
    for issue in feedback[:5]:
        payload['validation_feedback'].append(issue)
        if model_client.assessment_input_tokens(settings, instructions=instructions, payload=payload, schema=schema) > allowance:
            payload['validation_feedback'].pop()
    if not payload['validation_feedback']:
        raise model_client.ModelError('There is no room for correction feedback in this request.', 'review_required')


def assess_matter(settings: Settings, inputs: AssessmentInput, *,
                  feedback: list[str] | None = None) -> AssessmentAttempt:
    """Make one checked attempt; the caller controls retries and persistence."""
    context, evidence, retrieval_mode, aliases, payload = _assessment_payload(settings, inputs, feedback)
    trace = None
    output = None
    try:
        instructions = load_instructions('matter-assessment')
        schema = AssessmentSelection.response_schema(inputs.amendments)
        fit_validation_feedback(settings, payload, instructions, schema)
        body, trace = model_client.generate(
            settings, instructions=instructions, payload=payload, schema=schema, task='assessment')
        trace.update(retrieval_mode=retrieval_mode, evidence_passages=len(evidence),
                     available_passages=len(context['evidence']))
        selection = AssessmentSelection.model_validate(body)
        expected = {amendment.id: amendment.clause_ref for amendment in inputs.amendments}
        missing = [f'{clause_ref} ({key})' for key, clause_ref in expected.items() if key not in selection.clauses]
        unexpected = sorted(selection.clauses.keys() - expected.keys())
        if missing or unexpected:
            errors = ['Return one assessment under each supplied amendment ID in clauses.']
            if missing:
                errors.append('Missing assessments for ' + ', '.join(missing) + '.')
            if unexpected:
                errors.append('Remove unexpected amendment IDs ' + ', '.join(unexpected) + '.')
            return AssessmentAttempt(output=None, errors=errors, trace=trace)
        for clause in selection.clauses.values():
            if clause.recommendation is None:
                clause.recommendation_reason = None
            # An ordinary acceptance by Commercial Counsel needs no escalation.
            if (clause.recommendation == 'accept'
                    and clause.classification in {'within_standard', 'within_fallback'}
                    and clause.approval_roles == ['CC']):
                clause.approval_roles = []
        output, errors = attach_source_text(selection, evidence, aliases, context['amendments'])
        for clause in output.clauses:
            if clause.recommendation and not clause.recommendation_reason:
                errors.append(f'{clause.amendment_id}: provide one sentence explaining the recommendation, with citations.')
            if clause.recommendation == 'accept' and clause.fallback_id == 'G4':
                supported_checks = {condition.prior_concession_check for condition in clause.conditions
                                    if condition.met is True and condition.evidence_ids}
                if not {'same_group', 'in_force', 'same_or_narrower_scope'} <= supported_checks:
                    errors.append(f'{clause.amendment_id}: G4 acceptance needs three separately cited conditions '
                                  'with prior_concession_check set to same_group, in_force and same_or_narrower_scope.')
        resolve_scoped_fallbacks(output, context, evidence)
        errors.extend(validate_assessment(output, {**context, 'evidence': evidence},
                                          source_evidence=context['evidence']))
        if not inputs.is_batch:
            errors.extend(_attachment_coverage_errors(inputs, output))
    except ValidationError as exc:
        errors = [f"Output schema: {error['loc']}: {error['type']}" for error in exc.errors()]
    except model_client.ModelError as exc:
        if exc.status != 'review_required':
            raise
        errors = [str(exc)]
    return AssessmentAttempt(output=output, errors=list(dict.fromkeys(errors)), trace=trace)
