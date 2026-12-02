"""Bounded orchestration checks. All extraction and inference are mocked locally."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from backend.app import pipeline
from backend.app.config import Settings
from backend.app.model_client import ModelError
from backend.app.models import Evidence, ExtractionResult, ProcessingIssue
from backend.app.store import Store
from tests import assessment_response
from tests.test_workflow import ready_run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def review(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture-key')
    monkeypatch.delenv('ASSESSMENT_INPUT_TOKEN_BUDGET', raising=False)
    settings = Settings(root=tmp_path, state_dir=tmp_path / 'state',
                        playbook_path=ROOT / 'playbook.md', baseline_path=ROOT / 'msa_standard.md')
    store = Store(settings.state_dir / 'reviews.sqlite3')
    prepared = ready_run(store)
    valid = {'clauses': [deepcopy(prepared['clauses'][0]['assessment'])]}
    extracted = ExtractionResult.model_validate({
        'amendments': prepared['amendments'],
        'evidence': [e for e in prepared['evidence'] if e['kind'] != 'policy'],
        'documents': [], 'issues': []})
    prepared.update(status='queued', evidence=[], amendments=[], clauses=[])
    prepared['summary'] = {'text':'', 'evidence_ids':[], 'edited':False, 'stale':True}
    store.save(prepared)
    calls = []
    def extract(*args):
        calls.append('extract')
        return extracted
    monkeypatch.setattr(pipeline, 'extract_matter', extract)
    # Failing here also prevents accidental provider use if a test omits its stub.
    def forbidden(*args, **kwargs):
        raise AssertionError('Inference must be explicitly mocked in pipeline tests')
    monkeypatch.setattr('backend.app.model_client.generate', forbidden)
    return settings, store, prepared['id'], valid, calls


def trace(task):
    return {'task':task, 'provider':'synthetic-fixture', 'model':'not-a-model',
            'duration_seconds':0, 'usage':{}}


def summary():
    return {'findings': [
        {'text': text, 'citations': [{'evidence_id': 'fixture-source'}]}
        for text in ['Synthetic review is ready.', 'Check its cited evidence.', 'Confirm the proposed terms.']
    ]}


def test_missing_key_preserves_extraction_for_retry(review, monkeypatch):
    settings, store, run_id, valid, calls = review
    def no_key(*args, **kwargs):
        raise ModelError('No local fixture credential', 'needs_configuration')
    monkeypatch.setattr('backend.app.model_client.generate', no_key)
    pipeline.process_run(settings, store, run_id)
    blocked = store.get(run_id)
    assert blocked['status'] == 'needs_configuration'
    assert blocked['evidence'] and blocked['amendments']
    assert not blocked['clauses']
    def succeed(*args, task, **kwargs):
        return (assessment_response(**valid) if task == 'assessment' else summary()), trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', succeed)
    pipeline.process_run(settings, store, run_id)
    assert calls == ['extract']
    assert store.get(run_id)['status'] == 'ready'


@pytest.mark.parametrize(('recommendation', 'roles', 'status'), [
    ('accept', ['CC'], 'ready'),
    ('accept', ['CC', 'GC'], 'review_required'),
    ('accept', ['UNKNOWN'], 'review_required'),
    ('escalate', ['CC'], 'review_required'),
])
def test_counsel_acceptance_needs_no_escalation(review, monkeypatch, recommendation, roles, status):
    settings, store, run_id, valid, _ = review
    valid['clauses'][0].update(recommendation=recommendation, approval_roles=roles)

    def respond(*args, task, **kwargs):
        return (assessment_response(**valid) if task == 'assessment' else summary()), trace(task)

    monkeypatch.setattr('backend.app.model_client.generate', respond)
    pipeline.process_run(settings, store, run_id)
    run = store.get(run_id)
    assert run['status'] == status
    if status == 'ready':
        assert run['clauses'][0]['assessment']['approval_roles'] == []
        assert [call['task'] for call in run['model_runs']] == ['assessment', 'summary']
    else:
        assert any('invalid escalation role' in error for error in run['validation_errors'])


def test_invalid_assessment_has_one_correction_with_feedback(review, monkeypatch):
    settings, store, run_id, valid, _ = review
    requests = []
    def generate(*args, task, payload, **kwargs):
        requests.append((task, deepcopy(payload)))
        if task == 'summary':
            return summary(), trace(task)
        if len(requests) == 1:
            bad = deepcopy(valid)
            bad['clauses'][0]['citations'][0]['evidence_id'] = 'unsupported-passage'
            return assessment_response(**bad), trace(task)
        return assessment_response(**valid), trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run_id)
    assert [task for task, _ in requests] == ['assessment','assessment','summary']
    assert requests[1][1]['validation_feedback']
    assert 'previous_output' not in requests[1][1]
    assert store.get(run_id)['status'] == 'ready'
    assert 'assessment_draft' not in store.get(run_id)
    assert not store.get(run_id)['reviewed']


def test_unvalidated_draft_survives_a_failed_correction_without_becoming_reviewable(review, monkeypatch):
    settings, store, run_id, candidate, _ = review
    candidate['clauses'][0]['approval_roles'] = ['UNKNOWN']

    def respond(*args, task, payload, **kwargs):
        assert task == 'assessment'
        if payload['validation_feedback']:
            raise ModelError('Provider asked us to retry later.', 'rate_limited')
        return assessment_response(**candidate), trace(task)

    monkeypatch.setattr('backend.app.model_client.generate', respond)
    pipeline.process_run(settings, store, run_id)
    saved = Store(store.path).get(run_id)
    assert saved['status'] == 'rate_limited' and not saved['clauses'] and not saved['reviewed']
    draft = saved['assessment_draft']
    assert draft['version'] == saved['version']
    citation = draft['output']['clauses'][0]['citations'][0]
    assert citation['quote'] == next(item['text'] for item in saved['evidence'] if item['id'] == citation['evidence_id'])
    assert any('invalid escalation role' in error for error in draft['errors'])


@pytest.mark.parametrize('temporary_first', [True, False])
def test_assessment_transport_and_one_correction_share_three_attempts(review, monkeypatch, temporary_first):
    settings, store, run_id, _, _ = review
    tasks, delays = [], []

    def respond(*args, task, **kwargs):
        tasks.append(task)
        if len(tasks) == (1 if temporary_first else 2):
            raise ModelError('Synthetic temporary failure', retry_delay=7)
        return {'clauses': 'invalid schema'}, trace(task)

    monkeypatch.setattr('backend.app.model_client.generate', respond)
    monkeypatch.setattr(pipeline.time, 'sleep', delays.append)
    pipeline.process_run(settings, store, run_id)
    assert tasks == ['assessment'] * 3
    assert delays == [7]
    assert not store.get(run_id)['clauses']


def test_correction_keeps_complete_feedback_that_fits(monkeypatch):
    from backend.app import model_client
    from backend.app.skills.matter_assessment import fit_validation_feedback

    monkeypatch.setattr(model_client, 'assessment_allowance', lambda settings: 3)
    monkeypatch.setattr(model_client, 'assessment_input_tokens', lambda *args, payload, **kwargs:
                        sum(len(message.split()) for message in payload['validation_feedback']))
    original = ['This whole message cannot fit.', 'Fix the citation.']
    payload = {'validation_feedback': original}
    fit_validation_feedback(None, payload, '', {})
    assert payload['validation_feedback'] == ['Fix the citation.']
    assert len(original) == 2


@pytest.mark.parametrize('outcome', ['ready', 'corrected', 'rate_limited', 'model_changed', 'review_required'])
def test_oversized_assessment_validates_linked_batches_before_releasing_review(review, monkeypatch, outcome):
    from backend.app import model_client

    settings, store, run_id, valid, _ = review
    snapshot = pipeline.extract_matter()
    amendment, = snapshot.amendments
    source, = snapshot.evidence
    amendment.clause_ref = '5.2'
    amendment.proposed_text = 'Apply the fee under clause 7.'
    for key, clause_ref in [('linked', '7.3'), ('separate', '20.1')]:
        evidence_id = f'{key}-source'
        snapshot.amendments.append(amendment.model_copy(update={
            'id': key, 'clause_ref': clause_ref, 'proposed_text': 'Proposed wording.', 'evidence_ids': [evidence_id],
        }))
        snapshot.evidence.append(source.model_copy(update={'id': evidence_id, 'locator': f'clause {clause_ref}'}))
    monkeypatch.setenv('LLM_MODEL', 'gpt-6.2-sol')
    monkeypatch.setenv('ASSESSMENT_INPUT_TOKEN_BUDGET', '2')
    monkeypatch.setattr(model_client, 'assessment_input_tokens', lambda *args, payload, **kwargs: len(payload['actual_amendments']))
    requests = []

    resuming = False

    def respond(*args, task, payload, schema, **kwargs):
        if task == 'summary':
            return summary(), trace(task)
        ids = [amendment['id'] for amendment in payload['actual_amendments']]
        assert schema['properties']['clauses']['required'] == ids
        requests.append(ids)
        assert payload['assessment_scope'] == 'batch'
        if ids == ['separate'] and outcome in {'rate_limited', 'model_changed'} and not resuming:
            raise ModelError('Daily allowance reached.', 'rate_limited', http_status=429, quotas=('daily',))
        clauses = []
        for amendment in payload['actual_amendments']:
            clause = deepcopy(valid['clauses'][0])
            clause['amendment_id'] = amendment['id']
            clause['citations'][0]['evidence_id'] = amendment['evidence_ids'][0]
            clause['rationale_citations'][0]['evidence_id'] = amendment['evidence_ids'][0]
            clause['recommendation_reason']['citations'][0]['evidence_id'] = amendment['evidence_ids'][0]
            clauses.append(clause)
        if outcome == 'corrected' and ids == ['new-amendment', 'linked']:
            if payload['validation_feedback']:
                assert 'unsupported-passage' in ' '.join(payload['validation_feedback'])
            else:
                clauses[1]['citations'][0]['evidence_id'] = 'unsupported-passage'
        facts = []
        if outcome == 'review_required':
            facts = [{'name': 'order_form_exists', 'value': 'false' if ids == ['separate'] else 'true',
                      'citations': clauses[0]['citations'][:1]}]
        return assessment_response(clauses, facts=facts), trace(task)

    monkeypatch.setattr(model_client, 'generate', respond)
    pipeline.process_run(settings, store, run_id)
    linked = ['new-amendment', 'linked']
    assert requests == [linked] * (2 if outcome == 'corrected' else 1) + [['separate']]
    run = store.get(run_id)
    expected_status = {'corrected': 'ready', 'model_changed': 'rate_limited'}.get(outcome, outcome)
    assert run['status'] == expected_status
    if outcome in {'ready', 'corrected'}:
        assert len(run['clauses']) == 3 and not run['validation_errors']
        expected_batches = [1, 1, 2] if outcome == 'corrected' else [1, 2]
        assert [trace['batch'] for trace in run['model_runs'] if trace['task'] == 'assessment'] == expected_batches
    else:
        assert not run['clauses']
        if outcome == 'review_required':
            assert 'conflicting values for order_form_exists' in ' '.join(run['validation_errors'])
        else:
            attempt = next(json.loads(event['detail']) for event in store.events(run_id)
                           if event['action'] == 'model_attempt_failed')
            assert attempt['batch'] == 2 and attempt['http_status'] == 429 and attempt['quotas'] == ['daily']
            assert len(run['assessment_progress']['outputs']) == 1
            resuming = True
            if outcome == 'model_changed':
                monkeypatch.setenv('LLM_MODEL', 'gpt-6.1-terra')
            requests.clear()
            reopened = Store(store.path)
            pipeline.process_run(settings, reopened, run_id)
            assert requests == ([linked] if outcome == 'model_changed' else []) + [['separate']]
            recovered = reopened.get(run_id)
            assert recovered['status'] == 'ready' and len(recovered['clauses']) == 3
            assert 'assessment_progress' not in recovered


@pytest.mark.parametrize('outcome', ['ready', 'unreadable', 'rate_limited', 'uncited', 'invalid_section'])
def test_oversized_required_pdf_is_read_by_section_before_assessment(review, monkeypatch, outcome):
    from backend.app import model_client

    settings, store, run_id, valid, _ = review
    run = store.get(run_id)
    run['matter']['documents'] = [{'document_id': 'merchant-paper', 'filename': 'terms.pdf', 'type': 'pdf'}]
    store.save(run)
    snapshot = pipeline.extract_matter()
    amendment, = snapshot.amendments
    amendment.clause_ref = '11.2'
    amendment.proposed_text = 'The merchant terms apply and prevail over this Agreement.'
    for number, text in enumerate(['Scope', 'Effective date', 'Restricts external notices.', 'Audit', 'Execution'], 1):
        snapshot.evidence.append(Evidence(
            id=f'paper-{number}', source_id='merchant-paper', kind='pdf', page=number,
            source_name='terms.pdf', locator=f'page {number}', text=text, section_heading=number != 3,
        ))
    if outcome == 'unreadable':
        snapshot.issues.append(ProcessingIssue(id='unreadable', source_id='merchant-paper',
                                              message='No readable text on page 6.'))

    def count(*args, payload, **kwargs):
        if 'passages' in payload:
            return 2 + len(payload['passages']) + len(payload.get('context', []))
        return sum(item['source_id'] == 'merchant-paper' for item in payload['evidence'])

    scanned, assessments = [], []

    def respond(*args, task, payload, **kwargs):
        if task == 'summary':
            return summary(), trace(task)
        if 'passages' in payload:
            scanned.extend(item['page'] for item in payload['passages'])
            if outcome == 'rate_limited' and len(scanned) > 2:
                raise ModelError('Daily allowance reached.', 'rate_limited')
            findings = [{'text': 'The attachment restricts notices.', 'evidence_ids': [item['id']],
                         'policy_refs': ['PB-09']}
                        for item in payload['passages'] if item['page'] == 3]
            if findings and outcome == 'invalid_section':
                findings[0]['evidence_ids'] = ['P999']
            return {'findings': findings}, trace(task)
        assessments.append(payload)
        finding, = payload['attachment_findings']
        clause = deepcopy(valid['clauses'][0])
        clause.update(classification='non_negotiable', recommendation='reject', policy_refs=['G6', 'PB-09'])
        if outcome != 'uncited':
            clause['citations'].append({'evidence_id': finding['evidence_ids'][0]})
        return assessment_response([clause]), trace(task)

    monkeypatch.setenv('LLM_MODEL', 'gpt-6.2-sol')
    monkeypatch.setenv('ASSESSMENT_INPUT_TOKEN_BUDGET', '4')
    monkeypatch.setattr('backend.app.skills.retrieve_evidence.similarity_scores',
                        lambda *args: [{'paper-2': 1.0}])
    monkeypatch.setattr(model_client, 'assessment_input_tokens', count)
    monkeypatch.setattr(model_client, 'generate', respond)
    pipeline.process_run(settings, store, run_id)

    run = store.get(run_id)
    if outcome == 'ready':
        assert run['status'] == 'ready' and scanned == [1, 2, 3, 4, 5]
        assert len(assessments) == 1
        passages = [item['locator'] for item in assessments[0]['evidence'] if item['source_id'] == 'merchant-paper']
        assert passages == ['page 1', 'page 2', 'page 3', 'page 5']
        clause, = run['clauses']
        assert any(citation['evidence_id'] == 'paper-3' for citation in clause['assessment']['citations'])
        assert {item['id'] for item in run['evidence']} >= {f'paper-{n}' for n in range(1, 6)}
    else:
        assert run['status'] == ('rate_limited' if outcome == 'rate_limited' else 'review_required')
        assert not run['clauses']
        if outcome != 'uncited':
            assert not assessments
        if outcome == 'unreadable':
            assert not scanned


def test_summary_shares_retry_budget_and_retains_successful_assessment(review, monkeypatch):
    settings, store, run_id, valid, _ = review
    tasks, delays = [], []

    def respond(*args, task, **kwargs):
        tasks.append(task)
        if task == 'assessment':
            return assessment_response(**valid), trace(task)
        if tasks.count('summary') == 1:
            raise ModelError('Synthetic temporary rate limit', 'rate_limited', retry_delay=3)
        return {'text': None}, trace(task)

    monkeypatch.setattr('backend.app.model_client.generate', respond)
    monkeypatch.setattr(pipeline.time, 'sleep', delays.append)
    pipeline.process_run(settings, store, run_id)
    assert tasks == ['assessment', 'summary', 'summary', 'summary']
    assert delays == [3]
    run = store.get(run_id)
    assert run['status'] == 'ready' and run['clauses'] and run['summary']['stale']


def test_summary_correction_names_the_required_fields(review, monkeypatch):
    settings, store, run_id, valid, _ = review
    feedback = []

    def respond(*args, task, payload, **kwargs):
        if task == 'assessment':
            return assessment_response(**valid), trace(task)
        feedback.append(payload.get('validation_feedback'))
        if len(feedback) == 1:
            return {'summary': 'Unstructured summary.'}, trace(task)
        return summary(), trace(task)

    monkeypatch.setattr('backend.app.model_client.generate', respond)
    pipeline.process_run(settings, store, run_id)
    assert len(feedback) == 2 and feedback[0] is None
    assert 'findings' in feedback[1] and 'evidence_id' in feedback[1]
    assert store.get(run_id)['summary']['text'] == ' '.join(f['text'] for f in summary()['findings'])


@pytest.mark.parametrize(('http_status', 'retry_delay', 'expected_waits'), [
    (429, 1, [1, 2]),
    (503, 0, [10, 30]),
    (503, 7, [7, 7]),
])
def test_two_temporary_retries_back_off_and_stop_at_three_calls(
    review, monkeypatch, http_status, retry_delay, expected_waits
):
    settings, store, run_id, _, _ = review
    calls, delays = [], []

    def temporarily_unavailable(*args, task, **kwargs):
        calls.append(task)
        status = 'rate_limited' if http_status == 429 else 'failed'
        raise ModelError('Provider is busy.', status, http_status=http_status, retry_delay=retry_delay)

    monkeypatch.setattr('backend.app.model_client.generate', temporarily_unavailable)
    monkeypatch.setattr(pipeline.time, 'sleep', delays.append)
    pipeline.process_run(settings, store, run_id)
    assert calls == ['assessment'] * 3
    assert delays == expected_waits
    assert store.get(run_id)['status'] == ('rate_limited' if http_status == 429 else 'failed')
    attempts = [json.loads(event['detail']) for event in store.events(run_id)
                if event['action'] == 'model_attempt_failed']
    assert [(event['task'], event['attempt']) for event in attempts] == [
        ('assessment', 1), ('assessment', 2), ('assessment', 3),
    ]


@pytest.mark.parametrize('failure', ['schema', 'malformed_json', 'invalid_citations', 'omitted_amendment'])
def test_repeated_invalid_assessment_never_becomes_ready(review, monkeypatch, failure):
    settings, store, run_id, valid, _ = review
    tasks = []
    def generate(*args, task, **kwargs):
        tasks.append(task)
        if failure == 'malformed_json':
            raise ModelError('Malformed JSON fixture', 'review_required')
        if failure == 'schema':
            return {'clauses':'wrong type'}, trace(task)
        if failure == 'omitted_amendment':
            return {'clauses': {}}, trace(task)
        bad = deepcopy(valid)
        bad['clauses'][0]['citations'][0]['evidence_id'] = 'unsupported-passage'
        return assessment_response(**bad), trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run_id)
    run = store.get(run_id)
    assert tasks == ['assessment', 'assessment']
    assert run['status'] == 'review_required'
    assert run['validation_errors'] and not run['clauses']
    assert run['evidence'] and not run['reviewed']


@pytest.mark.parametrize('failure', ['rate_limit', 'unknown_citation', 'schema'])
def test_summary_failure_retains_valid_review(review, monkeypatch, failure):
    settings, store, run_id, valid, _ = review
    def generate(*args, task, **kwargs):
        if task == 'assessment':
            return assessment_response(**valid), trace(task)
        if failure == 'rate_limit':
            raise ModelError('Synthetic quota state', 'rate_limited')
        if failure == 'schema':
            return {'text':None}, trace(task)
        result = summary()
        result['findings'][0]['citations'] = [{'evidence_id': 'not-a-source'}]
        return result, trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run_id)
    run = store.get(run_id)
    assert run['status'] == 'ready'
    assert run['clauses'] and run['summary']['stale']
    assert run['summary_error'] and not run['reviewed']


@pytest.mark.parametrize('citation_case', ['empty','unused_source','valid_repeated'])
def test_sales_summary_cites_validated_sources_without_inventing_or_duplicating_ids(review, monkeypatch, citation_case):
    settings, store, run_id, valid, _ = review
    def generate(*args, task, **kwargs):
        if task == 'assessment':
            return assessment_response(**valid), trace(task)
        result = summary()
        if citation_case == 'empty':
            result['findings'][0]['citations'] = []
        elif citation_case == 'unused_source':
            current = store.get(run_id)
            used = {citation['evidence_id'] for citation in current['clauses'][0]['assessment']['citations']}
            result['findings'][0]['citations'] = [{'evidence_id': next(
                e['id'] for e in current['evidence'] if e['id'] not in used)}]
        else:
            result['findings'][0]['citations'] *= 2
        return result, trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run_id)
    run = store.get(run_id)
    assert run['status'] == 'ready' and run['clauses']
    if citation_case == 'valid_repeated':
        assert run['summary']['evidence_ids'] == ['fixture-source']
        assert not run['summary']['stale']
    else:
        assert run['summary']['stale'] and run['summary_error']


@pytest.mark.parametrize('keep_counsel_summary', [False, True])
def test_summary_refresh_persists_cited_draft_and_preserves_counsel_wording(review, monkeypatch, keep_counsel_summary):
    settings, store, run_id, _, _ = review
    run = ready_run(store)
    if keep_counsel_summary:
        run['summary'].update(text='Counsel wording.', edited=True, accepted=True)
    monkeypatch.setattr('backend.app.model_client.generate', lambda *a, **kw: (summary(), trace('summary')))
    pipeline.refresh_summary(settings, store, run)
    draft = run['summary']['ai_draft']
    assert len(draft['findings']) == 3
    source = next(entry for entry in run['evidence'] if entry['id'] == 'fixture-source')
    assert all(finding['citations'] == [{'evidence_id': source['id'], 'quote': source['text']}]
               for finding in draft['findings'])
    if keep_counsel_summary:
        assert run['summary']['text'] == 'Counsel wording.'
        assert 'findings' not in run['summary']
    else:
        assert run['summary']['findings'] == draft['findings']
        assert run['summary']['text'] == draft['text']
