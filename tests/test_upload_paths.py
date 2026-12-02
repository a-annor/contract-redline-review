"""Review inputs through the registry and document upload entry points."""
import json

import pytest

from backend.app.model_client import ModelError
from tests.test_api import api
from tests.test_extraction import make_word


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
            'document_id': 'registry-markup', 'filename': 'registry-markup.docx',
            'type': 'docx', 'description': 'Registry markup', 'role': 'markup', 'bucket': 'redlines',
        }, {
            'document_id': 'registry-source', 'filename': 'registry-reference.pdf',
            'type': 'pdf', 'description': 'Test attachment', 'role': 'supporting', 'bucket': 'supporting',
        }],
    }
    (settings.root / 'matters.json').write_text(json.dumps([matter]))
    jobs = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: jobs.append(args))

    def no_model(*args, **kwargs):
        raise ModelError('Model disabled for this test.', 'needs_configuration')

    monkeypatch.setattr('backend.app.model_client.generate', no_model)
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


@pytest.fixture
def tracked_markup(tmp_path):
    def create(name, clause):
        path = tmp_path / name
        make_word(path, f'''<w:p><w:r><w:t>{clause} Pay within </w:t></w:r>
            <w:del w:id="1"><w:r><w:delText>30</w:delText></w:r></w:del>
            <w:ins w:id="2"><w:r><w:t>60</w:t></w:r></w:ins>
            <w:r><w:t> days.</w:t></w:r></w:p>''')
        return path.name, path.read_bytes()

    return create


@pytest.mark.parametrize('support', [None, 'clean', 'tracked'])
def test_uploaded_markup_drives_review_with_optional_support(registry, tracked_markup, tmp_path, support):
    client, app, _, matter, jobs = registry

    markup = tracked_markup('Current markup.docx', '12.1')
    files = [('markup', markup)]
    if support == 'clean':
        prior = tmp_path / 'Signed terms.docx'
        make_word(prior, '<w:p><w:r><w:t>22.1 Prior terms apply to the original agreement.</w:t></w:r></w:p>')
        files.append(('files', (prior.name, prior.read_bytes())))
    elif support == 'tracked':
        files.append(('files', tracked_markup('Prior agreement.docx', '22.1')))
    response = client.post(
        '/api/runs/with-documents', headers={'X-Verity-Upload': '1'},
        data={'title': 'Uploaded review', 'matter_id': matter['matter_id'], 'actor_id': 'counsel-demo'},
        files=files,
    )

    assert response.status_code == 201, response.text
    (process, *args), = jobs
    process(*args)
    run = app.state.store.get(response.json()['id'])
    assert run['matter']['merchant'] == matter['merchant']
    assert run['matter']['deal'] == matter['deal']
    assert run['matter']['redlines'] == []
    assert run['matter']['cover_note'] == matter['cover_note']
    assert any(entry['source_id'] == 'cover_note' and entry['text'] == matter['cover_note'] for entry in run['evidence'])
    documents = run['matter']['documents']
    assert [(doc['role'], doc['bucket']) for doc in documents] == (
        [('markup', 'redlines'), ('supporting', 'supporting')] if support else [('markup', 'redlines')]
    )
    amendment, = run['amendments']
    assert amendment['clause_ref'] == '12.1'
    assert amendment['original_text'] == 'Pay within 30 days.'
    assert amendment['proposed_text'] == 'Pay within 60 days.'
    assert amendment['discrepancies'] == []
    source_id = documents[0]['document_id']
    original = client.get(f'/api/runs/{run["id"]}/sources/{source_id}')
    assert original.status_code == 200 and original.content == markup[1]
    if support:
        evidence = [row['text'] for row in run['evidence'] if row['source_id'] == documents[1]['document_id']]
        expected = 'Prior terms apply' if support == 'clean' else 'Pay within 60 days.'
        assert any(expected in text for text in evidence)


@pytest.mark.parametrize('with_support', [False, True])
def test_browser_review_uses_registry_tracker_without_markup(registry, tracked_markup, with_support):
    client, app, settings, matter, jobs = registry
    # A browser FormData request is multipart even when it only contains text fields.
    fields = [('title', (None, 'Tracker review')), ('matter_id', (None, matter['matter_id'])),
              ('actor_id', (None, 'counsel-demo'))]
    if with_support:
        fields.append(('files', tracked_markup('Prior agreement.docx', '22.1')))
    response = client.post('/api/runs/with-documents', headers={'X-Verity-Upload': '1'}, files=fields)

    assert response.status_code == 201, response.text
    (process, *args), = jobs
    process(*args)
    run = app.state.store.get(response.json()['id'])
    tracker, = matter['redlines']
    amendment, = run['amendments']
    assert amendment['clause_ref'] == tracker['clause_ref']
    assert amendment['proposed_text'] == tracker['proposed_text']
    evidence = {entry['id']: entry for entry in run['evidence']}
    assert {evidence[eid]['kind'] for eid in amendment['evidence_ids']} == {'tracker'}
    assert not run['issues']
    if with_support:
        document, = run['matter']['documents']
        assert document['role'] == 'supporting'
        assert any(row['kind'] == 'docx' and row['source_id'] == document['document_id']
                   for row in run['evidence'])
    else:
        assert not run['matter']['documents']
        assert not (settings.state_dir / 'uploads').exists()


@pytest.mark.parametrize(('case', 'status', 'message'), [
    ('missing', 422, 'Upload a tracked-changes Word file'),
    ('multiple', 422, 'Choose one tracked-changes Word file'),
    ('wrong_format', 415, 'Word (.docx)'),
    ('no_revisions', 422, 'tracked text changes'),
    ('invalid_support', 422, 'Broken.pdf'),
    ('reviewer', 409, 'Commercial Counsel'),
])
def test_rejected_document_upload_leaves_no_run_or_files(
    registry, tracked_markup, tmp_path, case, status, message,
):
    client, app, settings, matter, jobs = registry
    valid = ('markup', tracked_markup('Current.docx', '12.1'))
    files = [valid]
    if case == 'missing':
        matter['redlines'] = []
        (settings.root / 'matters.json').write_text(json.dumps([matter]))
        files = [('files', valid[1])]
    elif case == 'multiple':
        files.append(valid)
    elif case == 'wrong_format':
        files = [('markup', ('Markup.pdf', b'pdf'))]
    elif case == 'no_revisions':
        plain = tmp_path / 'Plain.docx'
        make_word(plain, '<w:p><w:r><w:t>12.1 Pay within 30 days.</w:t></w:r></w:p>')
        files = [('markup', (plain.name, plain.read_bytes()))]
    elif case == 'invalid_support':
        files.append(('files', ('Broken.pdf', b'invalid PDF')))

    response = client.post(
        '/api/runs/with-documents', headers={'X-Verity-Upload': '1'},
        data={'title': 'Upload review', 'matter_id': matter['matter_id'],
              'actor_id': 'gc-demo' if case == 'reviewer' else 'counsel-demo'},
        files=files,
    )

    assert response.status_code == status, response.text
    assert message.lower() in response.json()['detail'].lower()
    assert not app.state.store.list() and not jobs
    assert not list((settings.state_dir / 'uploads').glob('*'))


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
