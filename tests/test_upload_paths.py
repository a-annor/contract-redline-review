"""Regression checks for starting registry reviews with optional attachments."""
import json

import pytest

from tests.test_api import api


@pytest.fixture
def registry(api, monkeypatch):
    client, app, settings = api
    matter = {
        'matter_id': 'test-matter',
        'merchant': {'legal_name': 'Test Merchant'},
        'deal': {'deal_stage': 'Test stage'},
        'cover_note': 'Generated review fixture.',
        'redlines': [{
            'redline_id': 'test-redline', 'clause_ref': '9', 'clause_title': 'Test clause',
            'original_text': 'Thirty days.', 'proposed_text': 'Sixty days.',
        }],
        'documents': [{
            'document_id': 'registry-source', 'filename': 'registry-reference.pdf',
            'type': 'pdf', 'description': 'Test attachment', 'role': 'supporting', 'bucket': 'supporting',
        }],
    }
    (settings.root / 'matters.json').write_text(json.dumps([matter]))
    jobs = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: jobs.append(args))
    return client, app, settings, matter, jobs


def test_registry_review_starts_without_uploading_files(registry):
    client, app, settings, matter, jobs = registry
    response = client.post('/api/runs', json={
        'title': 'Registry review', 'matter_id': matter['matter_id'], 'actor_id': 'counsel-demo',
    })

    assert response.status_code == 201
    run = app.state.store.get(response.json()['id'])
    assert run['lifecycle'] == 'in_progress'
    for key in ('deal', 'merchant', 'cover_note', 'redlines', 'documents'):
        assert run['matter'][key] == matter[key]
    assert len(jobs) == 1 and jobs[0][-1] == run['id']
    assert not (settings.state_dir / 'uploads').exists()


@pytest.mark.parametrize(('payload_sizes', 'limit', 'value', 'status'), [
    ([1, 1, 1, 1, 1, 1], 'MAX_FILES', 5, 400),
    ([6], 'MAX_FILE_BYTES', 5, 413),
    ([4, 4], 'MAX_UPLOAD_BYTES', 7, 413),
])
def test_attachment_limits_are_enforced_before_run_creation(
    registry, monkeypatch, payload_sizes, limit, value, status,
):
    client, app, settings, matter, jobs = registry
    monkeypatch.setattr(f'backend.app.uploads.{limit}', value)
    response = client.post(
        '/api/runs/with-supporting-documents',
        headers={'X-Verity-Upload': '1'},
        data={'title': 'Upload review', 'matter_id': matter['matter_id'], 'actor_id': 'counsel-demo'},
        files=[('files', (f'file-{index}.pdf', b'X' * size)) for index, size in enumerate(payload_sizes)],
    )

    assert response.status_code == status
    assert not app.state.store.list() and not jobs
    assert not (settings.state_dir / 'uploads').exists()
