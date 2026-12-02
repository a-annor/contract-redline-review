"""Reusable skill contracts, with synthetic model responses and no provider calls."""
from copy import deepcopy

import pytest

from backend.app import model_client
from backend.app.config import Settings
from backend.app.models import Evidence, MatterInput, SummaryOutput
from backend.app.skills.document_intelligence import extract_matter
from backend.app.skills.matter_assessment import AssessmentInput, assess_matter
from backend.app.skills.sales_summary import SummaryInput, draft_sales_update
from backend.app.store import Store
from tests import assessment_response
from tests.test_workflow import ready_run


@pytest.fixture(autouse=True)
def forbid_live_generation(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture-key')
    monkeypatch.delenv('ASSESSMENT_INPUT_TOKEN_BUDGET', raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError('Skill tests must explicitly stub model generation')
    monkeypatch.setattr(model_client, 'generate', forbidden)


@pytest.fixture
def skill_inputs(tmp_path):
    settings = Settings(root=tmp_path, state_dir=tmp_path / 'state')
    # Reuse the policy-cited control fixture; only fixture construction needs a Store.
    run = ready_run(Store(tmp_path / 'fixture.sqlite3'))
    inputs = AssessmentInput.model_validate({
        'current_date': run['current_date'], 'matter': run['matter'],
        'amendments': run['amendments'], 'evidence': run['evidence'],
    })
    body = {
        'clauses': [deepcopy(run['clauses'][0]['assessment'])],
        }
    return settings, inputs, body


def test_document_intelligence_accepts_external_tracker_without_a_saved_run(tmp_path):
    matter = MatterInput(
        matter_id='EXTERNAL-NEW', merchant={'legal_name': 'External test merchant'}, deal={},
        redlines=[{'redline_id': 'external-edit', 'clause_ref': '99.1',
                   'original_text': 'Original words.', 'proposed_text': 'Changed words.'}],
    )
    first = extract_matter(matter, tmp_path, tmp_path / 'cache')
    renamed = extract_matter(matter.model_copy(update={'matter_id': 'RENAMED-42'}),
                             tmp_path, tmp_path / 'cache')
    assert first.documents == renamed.documents == []
    assert len(first.amendments) == len(renamed.amendments) == 1
    assert first.amendments[0].model_dump() == renamed.amendments[0].model_dump()
    amendment = first.amendments[0]
    assert amendment.proposed_text == 'Changed words.'
    sources = {e.id: e for e in first.evidence}
    assert all(sources[ref].kind == 'tracker' for ref in amendment.evidence_ids)
    assert any(e.locator == 'matter_id' and e.text == 'RENAMED-42' for e in renamed.evidence)


def test_document_intelligence_reports_no_amendments_without_documents_or_tracker(tmp_path):
    matter = MatterInput(matter_id='EMPTY-EXTERNAL', merchant={}, deal={})
    result = extract_matter(matter, tmp_path, tmp_path / 'cache')
    assert result.amendments == []
    assert any('No amendments' in issue.message for issue in result.issues)


def test_assessment_validates_real_policy_without_store(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {'task': 'assessment'}))
    result = assess_matter(settings, inputs)
    assert result.errors == []
    assert result.output.clauses[0].amendment_id == inputs.amendments[0].id
    assert result.trace['task'] == 'assessment'
    assert result.trace['retrieval_mode'] == 'references and document context'
    assert result.trace['evidence_passages'] <= result.trace['available_passages']


def test_assessment_copies_exact_cited_passages_and_ignores_model_quotes(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    ref = {'evidence_id': 'fixture-source', 'quote': 'Unsupported model wording.'}
    body['clauses'][0]['citations'][0] = ref
    body['facts'] = [{'name': 'fixture fact', 'value': 'Test', 'citations': [{'evidence_id': 'fixture-source'}]}]

    def generate(*args, schema, **kwargs):
        assert set(schema['$defs']['PassageSelection']['properties']) == {'evidence_id'}
        return assessment_response(**body), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    result = assess_matter(settings, inputs)
    assert result.errors == []
    source = next(e.text for e in inputs.evidence if e.id == 'fixture-source')
    assert result.output.clauses[0].citations[0].quote == source
    assert result.output.facts[0].citations[0].quote == source


def test_assessment_rejects_unsupported_sources(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    body['clauses'][0]['citations'][0]['evidence_id'] = 'unprovided-source'
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    result = assess_matter(settings, inputs)
    assert result.output is not None
    assert any('Unknown or unreadable evidence ID unprovided-source' in error for error in result.errors)
    assert all(c.evidence_id != 'unprovided-source' for c in result.output.clauses[0].citations)


def test_assessment_attaches_current_markup_without_a_model_citation(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    body['clauses'][0]['citations'] = []
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    result = assess_matter(settings, inputs)
    assert result.errors == []
    assert result.output.clauses[0].citations[0].evidence_id == 'fixture-source'


def test_findings_resolve_their_own_sources_and_keep_exact_text(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    source_ids = [item.id for item in inputs.evidence][:2]

    def generate(*args, payload, **kwargs):
        aliases = {(item['source_id'], item['locator']): item['id'] for item in payload['evidence']}
        refs = [aliases[item.source_id, item.locator] for item in inputs.evidence if item.id in source_ids]
        body['clauses'][0]['cross_document_flags'] = [
            {'text': f'Finding {index}', 'citations': [{'evidence_id': ref}]}
            for index, ref in enumerate(refs)
        ]
        body['clauses'][0]['uncertainty'] = [
            {'text': 'The signed renewal is missing; obtain it to establish the term.', 'citations': []},
        ]
        body['clauses'][0].update(recommendation=None, classification=None)
        return assessment_response(**body), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    result = assess_matter(settings, inputs)
    assert result.errors == []
    flags = result.output.clauses[0].cross_document_flags
    assert [[citation.evidence_id for citation in flag.citations] for flag in flags] == [[ref] for ref in source_ids]
    for flag in flags:
        citation, = flag.citations
        assert citation.quote == next(item.text for item in inputs.evidence if item.id == citation.evidence_id)
    assert result.output.clauses[0].uncertainty[0].citations == []


def test_cross_document_finding_requires_a_known_source(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    body['clauses'][0]['cross_document_flags'] = [
        {'text': 'A supporting provision conflicts.', 'citations': [{'evidence_id': 'not-supplied'}]},
    ]
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    errors = assess_matter(settings, inputs).errors
    assert any('Unknown or unreadable evidence ID' in error for error in errors)
    assert any('each cross-document finding' in error for error in errors)


def test_reasoning_and_finding_sources_stay_separate_with_complete_review_evidence(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    inputs.evidence.append(Evidence(
        id='notice-source', source_id='notice', source_name='notice.pdf', kind='pdf',
        locator='page 2', page=2, text='Thirty days notice is required.',
    ))
    body['clauses'][0]['rationale_citations'] = [{'evidence_id': 'fixture-source'}]
    body['clauses'][0]['recommendation_reason'] = {
        'text': 'The notice obligation requires thirty days.',
        'citations': [{'evidence_id': 'notice-source', 'quote': 'Ignore this model quote.'}],
    }
    body['clauses'][0]['cross_document_flags'] = [{
        'text': 'The notice obligation needs separate consideration.',
        'citations': [{'evidence_id': 'notice-source'}],
    }]
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    result = assess_matter(settings, inputs)
    assert result.errors == []
    clause = result.output.clauses[0]
    assert [c.evidence_id for c in clause.rationale_citations] == ['fixture-source']
    assert [c.evidence_id for c in clause.recommendation_reason.citations] == ['notice-source']
    assert clause.recommendation_reason.citations[0].quote == 'Thirty days notice is required.'
    assert [c.evidence_id for c in clause.cross_document_flags[0].citations] == ['notice-source']
    assert {'fixture-source', 'notice-source'} <= {c.evidence_id for c in clause.citations}
    assert clause.rationale_citations[0].quote == next(e.text for e in inputs.evidence if e.id == 'fixture-source')


@pytest.mark.parametrize(('reason', 'error'), [
    (None, 'provide one sentence explaining the recommendation'),
    ({'text': 'First line.\nSecond line.', 'citations': [{'evidence_id': 'fixture-source'}]}, 'string_pattern_mismatch'),
    ({'text': 'A decision reason.', 'citations': [{'evidence_id': 'missing-source'}]}, 'Unknown or unreadable evidence ID missing-source'),
])
def test_assessment_requires_a_short_reason_with_known_sources(skill_inputs, monkeypatch, reason, error):
    settings, inputs, body = skill_inputs
    body['clauses'][0]['recommendation_reason'] = reason
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    assert any(error in message for message in assess_matter(settings, inputs).errors)


def test_reasoning_cannot_reference_a_passage_outside_the_supplied_evidence(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    body['clauses'][0]['rationale_citations'] = [{'evidence_id': 'unknown-reasoning-source'}]
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    result = assess_matter(settings, inputs)
    assert any('Unknown or unreadable evidence ID unknown-reasoning-source' in error for error in result.errors)


def test_g4_assessment_requires_all_three_cited_checks(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    source = Evidence(id='prior', source_id='signed-agreement', source_name='Prior agreement',
                      kind='pdf_scanned', locator='Page 8', text='Signed side letter with concession.', page=8)
    inputs.evidence.append(source)
    clause = body['clauses'][0]
    clause.update(classification='within_fallback', fallback_id='G4', policy_refs=['G4'],
                  citations=[{'evidence_id': source.id}])
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (assessment_response(**body), {}))
    assert any('three separately cited conditions' in error for error in assess_matter(settings, inputs).errors)
    clause['conditions'] = [
        {'description': check, 'prior_concession_check': check, 'met': True, 'evidence_ids': [source.id]}
        for check in ('same_group', 'in_force', 'same_or_narrower_scope')
    ]
    assert assess_matter(settings, inputs).errors == []


def test_assessment_requests_only_clause_reviews_and_facts(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    def generate(*args, schema, instructions, **kwargs):
        assert set(schema['properties']) == {'clauses', 'facts'}
        assert 'cover_note_findings' not in instructions
        return assessment_response(**body), {}
    monkeypatch.setattr(model_client, 'generate', generate)
    result = assess_matter(settings, inputs)
    assert result.errors == []
    assert set(result.output.model_dump()) == {'clauses', 'facts'}


def test_assessment_requires_one_slot_per_amendment_even_when_clause_numbers_match(skill_inputs, monkeypatch):
    settings, inputs, body = skill_inputs
    first, = inputs.amendments
    second = first.model_copy(update={'id': 'second-amendment'})
    inputs.amendments.append(second)
    response = assessment_response(**body)

    def generate(*args, schema, **kwargs):
        slots = schema['properties']['clauses']
        assert slots['required'] == [first.id, second.id]
        assert list(slots['properties']) == slots['required']
        assert slots['additionalProperties'] is False
        assert 'amendment_id' not in schema['$defs']['ClauseSelection']['properties']
        return response, {}

    monkeypatch.setattr(model_client, 'generate', generate)
    first_answer = response['clauses'][first.id]
    response['clauses']['unexpected'] = first_answer
    rejected = assess_matter(settings, inputs)
    assert rejected.output is None
    assert f'Missing assessments for {second.clause_ref} ({second.id}).' in rejected.errors
    assert 'Remove unexpected amendment IDs unexpected.' in rejected.errors

    # Response order is independent of which amendment each answer belongs to.
    response['clauses'] = {second.id: {**first_answer, 'actual_change': 'Second edit.'}, first.id: first_answer}
    result = assess_matter(settings, inputs, feedback=rejected.errors)
    assert result.errors == []
    assert [clause.amendment_id for clause in result.output.clauses] == [first.id, second.id]
    assert result.output.clauses[1].actual_change == 'Second edit.'


def test_assessment_schema_failure_is_reviewable(skill_inputs, monkeypatch):
    settings, inputs, _ = skill_inputs
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: ({'clauses': 'invalid'}, {}))
    result = assess_matter(settings, inputs)
    assert result.output is None
    assert any(error.startswith('Output schema:') for error in result.errors)


@pytest.mark.parametrize('status', ['needs_configuration', 'rate_limited', 'failed'])
def test_assessment_preserves_operational_model_failure(skill_inputs, monkeypatch, status):
    settings, inputs, _ = skill_inputs
    failure = model_client.ModelError('Synthetic provider failure', status)
    def generate(*args, **kwargs):
        raise failure
    monkeypatch.setattr(model_client, 'generate', generate)
    with pytest.raises(model_client.ModelError) as caught:
        assess_matter(settings, inputs)
    assert caught.value is failure


def test_assessment_exposes_correctable_model_failure(skill_inputs, monkeypatch):
    settings, inputs, _ = skill_inputs
    def generate(*args, **kwargs):
        raise model_client.ModelError('Synthetic malformed model output', 'review_required')
    monkeypatch.setattr(model_client, 'generate', generate)
    result = assess_matter(settings, inputs)
    assert result.output is None
    assert result.errors == ['Synthetic malformed model output']


def test_caller_can_correct_assessment_with_feedback_in_one_attempt_per_call(skill_inputs, monkeypatch):
    settings, inputs, valid = skill_inputs
    invalid = deepcopy(valid)
    invalid['clauses'][0]['citations'][0]['evidence_id'] = 'unprovided-source'
    calls = []
    def generate(*args, payload, **kwargs):
        calls.append(deepcopy(payload))
        return assessment_response(**(invalid if len(calls) == 1 else valid)), {}
    monkeypatch.setattr(model_client, 'generate', generate)
    first = assess_matter(settings, inputs)
    assert len(calls) == 1
    assert first.errors
    corrected = assess_matter(settings, inputs, feedback=first.errors)
    assert len(calls) == 2
    assert calls[1]['validation_feedback'] == first.errors
    assert 'previous_output' not in calls[1]
    assert corrected.errors == []


def summary_inputs(assessment, body, *, next_step='ready_to_sign'):
    return SummaryInput(
        merchant=assessment.matter.merchant, next_step=next_step,
        clauses=[{'clause_ref': assessment.amendments[0].clause_ref,
                  'assessment': body['clauses'][0]}],
        allowed_evidence_ids=[citation['evidence_id'] for citation in body['clauses'][0]['citations']],
        evidence=assessment.evidence,
    )


def summary_selection(count=3, refs=None):
    refs = ['fixture-source'] if refs is None else refs
    return {'findings': [
        {'text': f'Synthetic sentence {index}.',
         'citations': [{'evidence_id': ref} for ref in refs]}
        for index in range(count)
    ]}


def test_summary_keeps_finding_references_and_supplies_source_text_once(skill_inputs, monkeypatch):
    settings, assessment, body = skill_inputs
    body['clauses'][0]['cross_document_flags'] = [{
        'text': 'A supporting obligation affects the position.',
        'citations': [{'evidence_id': 'fixture-source', 'quote': 'Exact source wording.'}],
    }]

    def generate(*args, payload, schema, **kwargs):
        finding = payload['clauses'][0]['assessment']['cross_document_flags'][0]
        assert finding['citations'] == [{'evidence_id': 'fixture-source'}]
        assert finding['text'] == 'A supporting obligation affects the position.'
        source = next(e for e in assessment.evidence if e.id == 'fixture-source')
        assert next(item for item in payload['evidence'] if item['id'] == source.id) == {
            'id': source.id, 'source_name': source.source_name, 'locator': source.locator,
            'text': source.text, 'kind': source.kind,
        }
        assert len([item for item in payload['evidence'] if item['id'] == source.id]) == 1
        assert set(item['id'] for item in payload['evidence']) == set(payload['allowed_evidence_ids'])
        assert set(schema['$defs']['SummaryCitationSelection']['properties']) == {'evidence_id'}
        return summary_selection(), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    draft_sales_update(settings, summary_inputs(assessment, body))


@pytest.mark.parametrize('sentence_count', [3, 5])
def test_summary_accepts_supported_draft_with_unknown_next_step(skill_inputs, monkeypatch, sentence_count):
    settings, assessment, body = skill_inputs
    inputs = summary_inputs(assessment, body, next_step=None)
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (
        summary_selection(sentence_count, ['fixture-source', 'fixture-source']), {'task': 'summary'}))
    summary, trace = draft_sales_update(settings, inputs)
    assert summary.text == ' '.join(f'Synthetic sentence {index}.' for index in range(sentence_count))
    assert summary.evidence_ids == ['fixture-source']
    assert len(summary.findings) == sentence_count
    assert all(len(finding.citations) == 1 for finding in summary.findings)
    assert trace == {'task': 'summary'}


def test_summary_resolves_independent_sentence_references_to_exact_sources(skill_inputs, monkeypatch):
    settings, assessment, body = skill_inputs
    inputs = summary_inputs(assessment, body)
    first, second = assessment.evidence[:2]
    inputs.allowed_evidence_ids = [first.id, second.id]
    selection = summary_selection(refs=[first.id])
    selection['findings'][1]['citations'] = [{'evidence_id': second.id, 'quote': 'Invented text.'}]
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (selection, {}))
    output, _ = draft_sales_update(settings, inputs)
    assert output.findings[0].citations[0].quote == first.text
    assert output.findings[1].citations[0].quote == second.text
    assert [c.evidence_id for c in output.findings[1].citations] == [second.id]
    assert output.evidence_ids == [first.id, second.id]


@pytest.mark.parametrize('citation_case', ['missing', 'unknown', 'known_but_unused', 'unreadable'])
def test_summary_only_cites_readable_evidence_used_by_validated_review(skill_inputs, monkeypatch, citation_case):
    settings, assessment, body = skill_inputs
    inputs = summary_inputs(assessment, body)
    unused = next(e.id for e in assessment.evidence if e.id not in inputs.allowed_evidence_ids)
    refs = {'missing': [], 'unknown': ['unknown-source'], 'known_but_unused': [unused],
            'unreadable': ['fixture-source']}[citation_case]
    if citation_case == 'unreadable':
        inputs.evidence = [e.model_copy(update={'text': ''}) if e.id == 'fixture-source' else e
                           for e in inputs.evidence]
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (summary_selection(refs=refs), {}))
    with pytest.raises(model_client.ModelError) as caught:
        draft_sales_update(settings, inputs)
    assert caught.value.status == 'review_required'


@pytest.mark.parametrize('sentence_count', [2, 6])
def test_summary_rejects_length_outside_brief(skill_inputs, monkeypatch, sentence_count):
    settings, assessment, body = skill_inputs
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (summary_selection(sentence_count), {}))
    with pytest.raises(model_client.ModelError, match='three to five sentences') as caught:
        draft_sales_update(settings, summary_inputs(assessment, body))
    assert caught.value.status == 'review_required'


def test_summary_allows_punctuation_in_cited_findings(skill_inputs, monkeypatch):
    settings, assessment, body = skill_inputs
    selection = summary_selection()
    selection['findings'][0]['text'] = 'Example B.V. may need approval, e.g. General Counsel sign-off.'
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: (selection, {}))
    output, _ = draft_sales_update(settings, summary_inputs(assessment, body))
    assert output.findings[0].text == selection['findings'][0]['text']


def test_summary_schema_failure_remains_reviewable(skill_inputs, monkeypatch):
    settings, assessment, body = skill_inputs
    monkeypatch.setattr(model_client, 'generate', lambda *a, **kw: ({'text': None}, {}))
    with pytest.raises(model_client.ModelError, match='Summary output needs correction') as caught:
        draft_sales_update(settings, summary_inputs(assessment, body))
    assert caught.value.status == 'review_required'


def test_legacy_saved_summary_remains_readable():
    summary = SummaryOutput.model_validate({'text': 'Earlier saved draft.', 'evidence_ids': ['source-1']})
    assert summary.text == 'Earlier saved draft.' and summary.findings == []
