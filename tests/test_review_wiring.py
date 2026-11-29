"""Cross-feature API paths use recorded sources and preserve review boundaries."""
from copy import deepcopy
from hashlib import sha256

import pytest

from backend.app.document_review import document_coverage
from backend.app.workflow import ACTORS
from tests.test_api import api, add_source, request_body, seed


def test_available_original_remains_accessible_when_another_source_disappears(api):
    client, app, settings = api
    run = seed(app)
    path = add_source(app, settings, run)
    other = settings.input_root/'missing.pdf'
    other.write_bytes(b'%PDF-1.7\nTemporary source')
    run['documents'].append({'id':'missing', 'filename':other.name, 'type':'pdf',
                            'status':'complete', 'source_hash':sha256(other.read_bytes()).hexdigest()})
    app.state.store.save(run)
    other.unlink()
    assert client.get(f'/api/runs/{run["id"]}/sources/attachment').content == path.read_bytes()
    assert client.get(f'/api/runs/{run["id"]}/sources/missing').status_code == 409
    assert client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm', json=request_body(run)).status_code == 409


@pytest.mark.parametrize('suffix,media', [('.webp','image/webp'),('.bmp','image/bmp'),('.tif','image/tiff'),('.tiff','image/tiff')])
def test_original_image_formats_match_the_supported_extraction_inputs(api, suffix, media):
    from PIL import Image
    client, app, settings = api
    run = seed(app)
    image = settings.input_root/f'original{suffix}'
    Image.new('RGB',(2,2),'white').save(image)
    run['documents'] = [{'id':'image', 'filename':image.name, 'type':'image',
                         'status':'complete', 'source_hash':sha256(image.read_bytes()).hexdigest()}]
    app.state.store.save(run)
    response = client.get(f'/api/runs/{run["id"]}/sources/image')
    assert response.status_code == 200 and response.content == image.read_bytes()
    assert response.headers['content-type'].startswith(media)


@pytest.mark.parametrize('status', ['queued','extracting','assessing','validating','summarizing'])
def test_source_openings_during_processing_persist_through_later_worker_saves(api, status):
    client, app, _ = api
    run = seed(app)
    run['status'] = status
    app.state.store.save(run)
    worker_snapshot = deepcopy(run)
    result = client.post(f'/api/runs/{run["id"]}/evidence/fixture-source/view', json=request_body(run))
    assert result.status_code == 200
    assert client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm', json=request_body(run)).status_code == 409
    app.state.store.save(worker_snapshot, preserve_views=True)
    restored = app.state.store.get(run['id'])
    assert restored['viewed_evidence_ids'] == ['fixture-source']
    assert 'fixture-source' in document_coverage(restored, ACTORS)['document_covered_evidence_ids']
    assert [event['action'] for event in app.state.store.events(run['id'])].count('document_opened') == 1


def test_archive_and_restore_advance_snapshot_time_without_changing_review_terms(api):
    _, app, _ = api
    run = seed(app)
    original = app.state.store.get(run['id'])
    app.state.store.set_archived(run['id'], True)
    archived = app.state.store.get(run['id'])
    app.state.store.set_archived(run['id'], False)
    restored = app.state.store.get(run['id'])
    assert original['updated_at'] < archived['updated_at'] < restored['updated_at']
    assert archived['archived'] and not restored['archived']
    assert restored['version'] == original['version']
    assert restored['clauses'] == original['clauses']


@pytest.mark.parametrize('document_ids', [['same','same'], ['policy'], ['baseline'], ['metadata'], ['tracker'], ['cover_note'], ['other_context'], ['  ']])
def test_custom_document_references_cannot_merge_originals_with_other_sources(api, document_ids):
    client, _, _ = api
    matter = {'matter_id':'new-matter', 'merchant':{}, 'deal':{},
              'documents':[{'document_id':value,'filename':f'source-{index}.pdf','type':'pdf'}
                           for index,value in enumerate(document_ids)]}
    response = client.post('/api/runs', json={'title':'New matter','matter':matter})
    assert response.status_code == 422


@pytest.mark.parametrize('status', ['needs_configuration','rate_limited','review_required','failed'])
def test_summary_refresh_errors_are_plain_language_and_preserve_saved_text(api, monkeypatch, status):
    from backend.app.model_client import ModelError
    client, app, _ = api
    run = seed(app)
    saved = deepcopy(run['summary'])
    def unavailable(*args):
        raise ModelError('Technical provider settings or HTTP 404 details', status)
    monkeypatch.setattr('backend.app.main.refresh_summary', unavailable)
    response = client.post(f'/api/runs/{run["id"]}/summary/refresh', json=request_body(run))
    assert response.status_code == 409
    assert 'unchanged' in response.json()['detail']
    assert 'HTTP' not in response.json()['detail'] and 'provider' not in response.json()['detail']
    assert app.state.store.get(run['id'])['summary'] == saved
