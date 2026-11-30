"""Recovery reuses successful extraction and invalidates decisions when evidence changes."""
from copy import deepcopy
from pathlib import Path

import pytest

from backend.app import pipeline
from backend.app.config import Settings
from backend.app.models import ExtractionResult, MatterInput
from backend.app.model_client import ModelError
from backend.app.store import Store
from tests.test_workflow import ready_run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def use_mocked_hosted_model(monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'fixture-key')
    monkeypatch.delenv('ASSESSMENT_INPUT_TOKEN_BUDGET', raising=False)


def settings_for(tmp_path):
    return Settings(root=tmp_path, input_root=tmp_path,
                    baseline_path=ROOT / 'msa_standard.md', playbook_path=ROOT / 'playbook.md')


def no_live_model(*args, **kwargs):
    raise ModelError('Local test: model is not configured.', 'needs_configuration')


def test_retry_recovers_temporary_ocr_failure_without_recreating_run(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    (tmp_path / 'support.pdf').write_bytes(b'%PDF-1.7\nSynthetic extraction fixture')
    matter = MatterInput(matter_id='independent', merchant={'legal_name': 'New merchant'}, deal={},
        documents=[{'document_id': 'support', 'filename': 'support.pdf', 'type': 'pdf'}],
        redlines=[{'redline_id': 'change', 'clause_ref': '19.1', 'original_text': 'Before', 'proposed_text': 'After'}])
    store = Store(tmp_path / 'reviews.sqlite3')
    run = store.create_run('Recovery test', matter.model_dump())
    attempts = []
    def extract_pages(*args, **kwargs):
        attempts.append(True)
        if len(attempts) == 1:
            raise RuntimeError('Temporary OCR model download failure')
        return {'status': 'success', 'engine': 'fixture', 'method': 'fixture',
                'pages': [{'page': 1, 'text': 'Recovered signed source.'}]}
    monkeypatch.setattr('backend.app.skills.document_intelligence.extract_pages', extract_pages)
    monkeypatch.setattr('backend.app.model_client.generate', no_live_model)
    pipeline.process_run(settings, store, run['id'])
    assert store.get(run['id'])['documents'][0]['status'] == 'failed'
    pipeline.process_run(settings, store, run['id'])
    recovered = store.get(run['id'])
    assert len(attempts) == 2
    assert recovered['documents'][0]['status'] == 'complete'
    assert any(e['text'] == 'Recovered signed source.' for e in recovered['evidence'])
    assert not recovered['issues']
    ids = [e['id'] for e in recovered['evidence']]
    assert len(ids) == len(set(ids))
    # A further credential retry reuses the now-complete saved extraction.
    pipeline.process_run(settings, store, run['id'])
    assert len(attempts) == 2


@pytest.mark.parametrize('prior_status', ['failed', 'partial'])
def test_changed_extraction_invalidates_assessments_but_preserves_human_audit(tmp_path, monkeypatch, prior_status):
    settings = settings_for(tmp_path)
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    run.update(status='failed', reviewed=True, facts=[{'name': 'old', 'value': 'old', 'citations': []}])
    run['documents'] = [{'id': 'support', 'filename': 'support.pdf', 'type': 'pdf',
                         'status': prior_status, 'source_hash': 'same-original', 'detail': 'OCR incomplete'}]
    run['issues'] = [{'id': 'gap', 'source_id': 'support', 'message': 'Incomplete extraction',
                      'blocking': True, 'disposition': None, 'owner': None}]
    run['summary'] = {'text': 'Counsel’s own Sales update.', 'edited': True, 'stale': False, 'evidence_ids': ['fixture-source']}
    run['escalations'] = [{'id': 'old-packet', 'stale': False, 'version': run['version'], 'clauses': []}]
    run['viewed_evidence_ids'] = ['fixture-source']
    run['role_evidence_views'] = {'gc-demo': ['fixture-source']}
    run['document_open_versions'] = {'gc-demo': {'document:fixture': 'old-stamp'}}
    original = deepcopy(run)
    store.save(run)
    refreshed = ExtractionResult.model_validate({key: run[key] for key in ('amendments', 'evidence', 'documents', 'issues')})
    refreshed.documents[0].status = 'complete'
    refreshed.issues = []
    refreshed.evidence = [e for e in refreshed.evidence if e.kind not in {'policy', 'baseline'}]
    monkeypatch.setattr(pipeline, 'extract_matter', lambda *args: refreshed)
    monkeypatch.setattr('backend.app.model_client.generate', no_live_model)
    pipeline.process_run(settings, store, run['id'])
    recovered = store.get(run['id'])
    assert recovered['version'] == original['version'] + 1
    assert not recovered['clauses'] and not recovered['facts'] and not recovered['reviewed']
    assert recovered['escalations'][0]['stale']
    assert recovered['summary']['text'] == original['summary']['text']
    assert recovered['summary']['edited'] and recovered['summary']['stale']
    for key in ('viewed_evidence_ids', 'role_evidence_views', 'document_open_versions'):
        assert recovered[key] == original[key]
    assert any(e['action'] == 'assessment_invalidated' for e in store.events(run['id']))


def test_same_partial_extraction_preserves_existing_dispositions_and_review(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    # Include exactly the reference snapshot that normal pipeline extraction stores.
    run['evidence'].extend(e.model_dump(mode='json') for e in pipeline.reference_evidence(settings.baseline_path, 'baseline'))
    run['documents'] = [{'id': 'support', 'filename': 'support.pdf', 'type': 'pdf',
                         'status': 'partial', 'source_hash': 'same-original', 'detail': 'OCR incomplete'}]
    run['issues'] = [{'id': 'gap', 'source_id': 'support', 'message': 'Incomplete extraction',
                      'blocking': True, 'disposition': 'Source requested again.', 'owner': 'Counsel'}]
    run['summary'].update(edited=True, text='Keep this human-authored summary.', stale=False)
    run['status'] = 'failed'
    original = deepcopy(run)
    store.save(run)
    refreshed = ExtractionResult.model_validate({key: run[key] for key in ('amendments', 'evidence', 'documents', 'issues')})
    refreshed.evidence = [e for e in refreshed.evidence if e.kind not in {'policy', 'baseline'}]
    refreshed.issues[0].disposition = refreshed.issues[0].owner = None
    monkeypatch.setattr(pipeline, 'extract_matter', lambda *args: refreshed)
    monkeypatch.setattr('backend.app.model_client.generate', lambda *args, **kwargs: pytest.fail('Unchanged assessment or edited summary was regenerated'))
    pipeline.process_run(settings, store, run['id'])
    recovered = store.get(run['id'])
    assert recovered['status'] == 'ready'
    assert recovered['version'] == original['version']
    assert recovered['clauses'] == original['clauses']
    assert recovered['issues'] == original['issues']
    assert recovered['summary'] == original['summary']


def test_reassessment_preserves_edited_summary_until_user_reconciles_it(tmp_path, monkeypatch):
    settings = settings_for(tmp_path)
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    run['status'] = 'failed'
    run['documents'] = [{'id': 'support', 'filename': 'support.pdf', 'type': 'pdf',
                         'status': 'partial', 'source_hash': 'same-original', 'detail': 'Incomplete'}]
    run['clauses'][0]['confirmed'] = True
    run['summary'].update(text='The user wrote this update.', edited=True, stale=False)
    store.save(run)
    refreshed = ExtractionResult.model_validate({key: run[key] for key in ('amendments', 'evidence', 'documents', 'issues')})
    refreshed.documents[0].status = 'complete'
    refreshed.evidence = [e for e in refreshed.evidence if e.kind not in {'policy', 'baseline'}]
    monkeypatch.setattr(pipeline, 'extract_matter', lambda *args: refreshed)
    calls = []
    def generate(*args, task, **kwargs):
        calls.append(task)
        assert task == 'assessment', 'Edited summaries must not be silently regenerated'
        return {'clauses': [run['clauses'][0]['assessment']], 'cover_note_assessment': 'No cover note supplied.'}, {'task': task}
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run['id'])
    recovered = store.get(run['id'])
    assert recovered['status'] == 'ready' and calls == ['assessment']
    assert not recovered['clauses'][0]['confirmed']
    assert recovered['clauses'][0]['version'] == recovered['version'] == 2
    assert recovered['summary']['text'] == 'The user wrote this update.'
    assert recovered['summary']['edited'] and recovered['summary']['stale']


def test_legacy_first_page_view_does_not_cover_recovered_page_of_same_file(tmp_path, monkeypatch):
    from backend.app.document_review import document_coverage
    from backend.app.models import Evidence
    from backend.app.workflow import ACTORS
    settings = settings_for(tmp_path)
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    run['status'] = 'failed'
    run['documents'] = [{'id': 'support', 'filename': 'support.pdf', 'type': 'pdf',
                         'status': 'partial', 'source_hash': 'same-original', 'detail': 'One page missing'}]
    # Legacy records only know that the first extracted passage was clicked.
    run['viewed_evidence_ids'] = ['fixture-source']
    run.pop('document_open_versions', None)
    store.save(run)
    refreshed = ExtractionResult.model_validate({key: run[key] for key in ('amendments', 'evidence', 'documents', 'issues')})
    refreshed.evidence = [e for e in refreshed.evidence if e.kind not in {'policy', 'baseline'}]
    first = refreshed.evidence[0]
    refreshed.evidence.append(Evidence.model_validate({**first.model_dump(), 'id': 'recovered-page',
                                                       'locator': 'page 2', 'text': 'Previously unread page.'}))
    refreshed.documents[0].status = 'complete'
    monkeypatch.setattr(pipeline, 'extract_matter', lambda *args: refreshed)
    monkeypatch.setattr('backend.app.model_client.generate', no_live_model)
    pipeline.process_run(settings, store, run['id'])
    recovered = store.get(run['id'])
    assert recovered['viewed_evidence_ids'] == ['fixture-source']
    assert 'recovered-page' not in document_coverage(recovered, ACTORS)['document_covered_evidence_ids']
    assert 'fixture-source' not in document_coverage(recovered, ACTORS)['document_covered_evidence_ids']


def test_opening_source_during_model_request_survives_processing_saves(tmp_path, monkeypatch):
    from backend.app.document_review import record_document_open
    from backend.app.workflow import ACTORS
    settings = settings_for(tmp_path)
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    valid = {'clauses': [deepcopy(run['clauses'][0]['assessment'])],
             'cover_note_assessment': 'No merchant cover note supplied.'}
    run.update(status='queued', clauses=[])
    store.save(run)
    def generate(*args, task, **kwargs):
        if task == 'assessment':
            concurrent = store.get(run['id'])
            record_document_open(concurrent, 'fixture-source', 'counsel-demo', ACTORS)
            concurrent['viewed_evidence_ids'] = ['fixture-source']
            concurrent['role_evidence_views'] = {'counsel-demo': ['fixture-source']}
            store.save(concurrent)
            store.event(concurrent, 'counsel-demo', 'evidence_viewed', 'fixture-source')
            return valid, {'task': task}
        return {'text': 'The review is prepared. Check the evidence. Confirm the proposed position.',
                'evidence_ids': ['fixture-source']}, {'task': task}
    monkeypatch.setattr('backend.app.model_client.generate', generate)
    pipeline.process_run(settings, store, run['id'])
    finished = store.get(run['id'])
    assert finished['status'] == 'ready'
    assert finished['viewed_evidence_ids'] == ['fixture-source']
    assert finished['role_evidence_views']['counsel-demo'] == ['fixture-source']
    assert finished['document_open_versions']['counsel-demo']
    assert any(event['action'] == 'evidence_viewed' for event in store.events(run['id']))
