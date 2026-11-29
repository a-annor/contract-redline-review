"""Bounded orchestration checks. All extraction and inference are mocked locally."""
from copy import deepcopy
from pathlib import Path

import pytest

from backend.app import pipeline
from backend.app.config import Settings
from backend.app.model_client import ModelError
from backend.app.models import ExtractionResult
from backend.app.store import Store
from tests.test_workflow import ready_run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def review(tmp_path, monkeypatch):
    settings = Settings(root=tmp_path, state_dir=tmp_path / 'state',
                        playbook_path=ROOT / 'playbook.md', baseline_path=ROOT / 'msa_standard.md')
    store = Store(settings.state_dir / 'reviews.sqlite3')
    prepared = ready_run(store)
    valid = {'clauses': [deepcopy(prepared['clauses'][0]['assessment'])],
             'cover_note_assessment': 'Synthetic control fixture; no legal accuracy claim.'}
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
    return {'text':'Synthetic review is ready. Check its cited evidence. Confirm the proposed terms.',
            'evidence_ids':['fixture-source']}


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
        return (valid if task == 'assessment' else summary()), trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', succeed)
    pipeline.process_run(settings, store, run_id)
    assert calls == ['extract']
    assert store.get(run_id)['status'] == 'ready'


def test_invalid_assessment_has_one_correction_with_feedback(review, monkeypatch):
    settings, store, run_id, valid, _ = review
    requests = []
    def generate(*args, task, payload, **kwargs):
        requests.append((task, deepcopy(payload)))
        if task == 'summary':
            return summary(), trace(task)
        if len(requests) == 1:
            bad = deepcopy(valid)
            bad['clauses'][0]['citations'][0]['quote'] = 'Invented quote'
            return bad, trace(task)
        return valid, trace(task)
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run_id)
    assert [task for task, _ in requests] == ['assessment','assessment','summary']
    assert requests[1][1]['validation_feedback']
    assert requests[1][1]['previous_output']['clauses'][0]['citations'][0]['quote'] == 'Invented quote'
    assert store.get(run_id)['status'] == 'ready'
    assert not store.get(run_id)['reviewed']


@pytest.mark.parametrize('failure', ['schema', 'malformed_json', 'invalid_citations'])
def test_repeated_invalid_assessment_never_becomes_ready(review, monkeypatch, failure):
    settings, store, run_id, valid, _ = review
    tasks = []
    def generate(*args, task, **kwargs):
        tasks.append(task)
        if failure == 'malformed_json':
            raise ModelError('Malformed JSON fixture', 'review_required')
        if failure == 'schema':
            return {'clauses':'wrong type'}, trace(task)
        bad = deepcopy(valid)
        bad['clauses'][0]['citations'][0]['quote'] = 'Invented quote'
        return bad, trace(task)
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
            return valid, trace(task)
        if failure == 'rate_limit':
            raise ModelError('Synthetic quota state', 'rate_limited')
        if failure == 'schema':
            return {'text':None}, trace(task)
        result = summary()
        result['evidence_ids'] = ['not-a-source']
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
            return valid, trace(task)
        result = summary()
        if citation_case == 'empty':
            result['evidence_ids'] = []
        elif citation_case == 'unused_source':
            current = store.get(run_id)
            used = {citation['evidence_id'] for citation in current['clauses'][0]['assessment']['citations']}
            result['evidence_ids'] = [next(e['id'] for e in current['evidence'] if e['id'] not in used)]
        else:
            result['evidence_ids'] *= 2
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
