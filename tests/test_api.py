"""Exercise real HTTP boundaries with synthetic stored states and no model network calls."""
from __future__ import annotations

from base64 import b64decode
from hashlib import sha256
from json import loads
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from tests.test_workflow import ready_run, finish_review

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def api(tmp_path):
    for filename in ['playbook.md', 'msa_standard.md']:
        (tmp_path / filename).write_bytes((ROOT / filename).read_bytes())
    (tmp_path / 'input').mkdir()
    settings = Settings(root=tmp_path, input_root=tmp_path/'input', state_dir=tmp_path/'state')
    app = create_app(settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, app, settings


def seed(app, **kwargs):
    run = ready_run(app.state.store, **kwargs)
    app.state.store.save(run)
    return run


def request_body(run, **kwargs):
    return {'expected_version':run['version'], 'actor_id':'counsel-demo', **kwargs}


def add_source(app, settings, run, status='complete'):
    # A real tiny PNG makes the original-file endpoint test representative.
    path = settings.input_root/'attachment.png'
    path.write_bytes(b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2WQAAAAASUVORK5CYII='))
    run['documents'].append({'id':'attachment', 'filename':path.name, 'type':'image',
                             'status':status, 'source_hash':sha256(path.read_bytes()).hexdigest(), 'detail':''})
    app.state.store.save(run)
    return path


def test_direct_http_calls_cannot_bypass_review_gate(api):
    client,app,_ = api
    run = seed(app,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    for suffix in ['complete','escalations']:
        decision = {'action':'escalate','reason':'The exception requires approval.'} if suffix == 'complete' else {}
        response=client.post(f'/api/runs/{run["id"]}/{suffix}',json=request_body(run, **decision))
        assert response.status_code == 409
    response=client.get(f'/api/runs/{run["id"]}/export.xlsx')
    assert response.status_code == 409
    assert not app.state.store.get(run['id'])['reviewed']
    actions=[event['action'] for event in app.state.store.events(run['id'])]
    assert actions.count('action_blocked') >= 2
    assert 'export_blocked' in actions


@pytest.mark.parametrize('previous_draft', ['', 'An older Sales update.'])
def test_save_review_records_decision_comment_and_sales_update_together(api, previous_draft):
    client, app, _ = api
    run = seed(app, action='counter', classification='outside_playbook', policy_ref='PB-01')
    store = app.state.store
    run['summary'].update(text=previous_draft, stale=True)
    store.save(run)
    url = f'/api/runs/{run["id"]}'
    comment = 'Ask the merchant to confirm the revised terms.'
    sales_update = 'Legal has reviewed the proposed terms. Ask the merchant to confirm the revision.'
    body = request_body(run, action='negotiate', reason=comment, summary_text=sales_update)

    blocked = client.post(f'{url}/complete', json=body)
    assert blocked.status_code == 409
    saved = store.get(run['id'])
    assert not saved['reviewed'] and not saved.get('review_decision')
    assert saved['summary'] == run['summary']
    assert not any(event['action'] == 'review_completed' for event in store.events(run['id']))

    clause, = run['clauses']
    for citation in clause['assessment']['citations']:
        opened = client.post(f'{url}/evidence/{citation["evidence_id"]}/view', json=request_body(run))
        assert opened.status_code == 200
    confirmed = client.post(f'{url}/clauses/{clause["amendment"]["id"]}/confirm', json=request_body(run))
    assert confirmed.status_code == 200

    for _ in range(2):
        completed = client.post(f'{url}/complete', json=body)
        assert completed.status_code == 200
        result = completed.json()
        assert result['reviewed'] and result['can_export']
        assert result['review_decision']['action'] == 'negotiate'
        assert result['review_decision']['reason'] == comment
        assert result['summary']['text'] == sales_update
        assert result['summary']['edited'] and not result['summary']['stale']
    assert sum(event['action'] == 'review_completed' for event in store.events(run['id'])) == 1

    edited = client.put(f'{url}/summary', json=request_body(run, text='Follow up with the merchant tomorrow.'))
    assert edited.status_code == 200
    assert edited.json()['summary']['text'] == 'Follow up with the merchant tomorrow.'
    assert edited.json()['review_decision'] == result['review_decision']
    if previous_draft:
        assert edited.json()['summary']['ai_draft'] == {
            'text': previous_draft, 'evidence_ids': run['summary']['evidence_ids'],
        }
    else:
        assert 'ai_draft' not in edited.json()['summary']


@pytest.mark.parametrize('edit', [False, True])
def test_counsel_can_accept_deal_summary_before_clause_review_is_complete(api, edit):
    client, app, _ = api
    run = seed(app)
    original = run['summary']
    text = 'Counsel will confirm the proposed signature timing.' if edit else original['text']
    url = f'/api/runs/{run["id"]}'

    accepted = client.put(f'{url}/summary', json=request_body(run, text=text))
    assert accepted.status_code == 200
    state = client.get(url).json()
    assert not state['reviewed'] and not state['can_complete'] and not state['can_export']
    assert state['summary']['accepted'] and state['summary']['edited'] is edit
    assert state['summary']['text'] == text
    assert state['summary']['ai_draft'] == {
        'text': original['text'], 'evidence_ids': original['evidence_ids'],
    }


def test_save_and_submit_freezes_review_and_routes_one_packet(api):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    store = app.state.store
    url = f'/api/runs/{run["id"]}'
    expected_summary = run['summary']['text']
    acceptance = client.put(f'{url}/summary', json=request_body(run, text=expected_summary, next_step='escalate'))
    assert acceptance.json()['summary']['accepted_next_step'] == 'escalate'
    body = request_body(run, action='escalate',
                        expected_summary_text=expected_summary, submit_escalation=True,
                        escalation_comments={'new-amendment': '  Please approve the proposed terms.  '})
    assert client.post(f'{url}/complete', json=body).status_code == 409
    assert not store.get(run['id'])['escalations']

    run = store.get(run['id'])
    finish_review(run)
    run['reviewed'] = False
    store.save(run)
    assert client.post(f'{url}/complete', json={**body, 'actor_id':'gc-demo'}).status_code == 409
    assert client.post(f'{url}/complete', json={**body, 'expected_version':run['version'] + 1}).status_code == 409
    assert client.post(f'{url}/complete', json={**body, 'expected_summary_text':None}).status_code == 409
    assert client.post(f'{url}/complete', json={**body, 'escalation_comments':{}}).status_code == 409
    assert client.post(f'{url}/complete', json={
        **body, 'escalation_comments':{'new-amendment':'   '},
    }).status_code == 422
    assert client.post(f'{url}/complete', json={
        **body, 'escalation_comments':{**body['escalation_comments'], 'unrelated':'Other terms.'},
    }).status_code == 409
    assert not store.get(run['id'])['reviewed'] and not store.get(run['id'])['escalations']
    first = client.post(f'{url}/complete', json=body)
    assert first.status_code == 200
    state = first.json()
    packet, = state['escalations']
    assert state['reviewed'] and state['can_export']
    assert state['matter_status'] == 'escalated'
    assert state['review_decision']['reason'] is None
    assert packet['review_decision'] == state['review_decision']
    assert packet['clauses'][0]['roles'] == ['GC']
    assert packet['clauses'][0]['terms'] == 'Proposed wording.'
    assert packet['clauses'][0]['counsel_comment'] == 'Please approve the proposed terms.'
    assert packet['clauses'][0]['rationale'] == run['clauses'][0]['assessment']['rationale']
    worklist = client.get('/api/decisions?actor_id=gc-demo').json()['decisions']
    assert worklist[0]['reason'] == 'Please approve the proposed terms.'

    repeated = client.post(f'{url}/complete', json=body)
    assert repeated.status_code == 200
    assert repeated.json()['escalations'] == [packet]
    altered = client.post(f'{url}/complete', json={
        **body, 'escalation_comments':{'new-amendment':'Different comment.'},
    })
    assert altered.status_code == 409
    assert store.get(run['id'])['escalations'] == [packet]
    audit = [event for event in store.events(run['id'])
             if event['action'] in ('review_completed', 'escalation_submitted')]
    assert [event['action'] for event in audit] == ['review_completed', 'escalation_submitted']
    assert audit[-1]['detail'] == packet['id']
    [reviewer_item] = client.get('/api/decisions?actor_id=gc-demo').json()['decisions']
    assert reviewer_item['submission_id'] == packet['id'] and reviewer_item['requested_at']
    assert client.get('/api/decisions?actor_id=hcl-demo').json()['decisions'] == []


def test_save_review_rejects_a_next_step_that_differs_from_clause_decisions(api):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    run['reviewed'] = False
    run['summary'].update(accepted=True)
    app.state.store.save(run)
    url = f'/api/runs/{run["id"]}/complete'
    body = request_body(run, action='negotiate', reason='Negotiate before seeking sign-off.',
                        expected_summary_text=run['summary']['text'])
    assert client.post(url, json={**body, 'submit_escalation':True}).status_code == 409
    blocked = client.post(url, json=body)
    assert blocked.status_code == 409
    assert 'next step follows the clause decisions' in blocked.json()['detail']
    saved = app.state.store.get(run['id'])
    assert not saved['reviewed'] and not saved['escalations']
    assert client.get('/api/decisions?actor_id=gc-demo').json()['decisions'] == []


def test_save_and_submit_reuses_the_saved_clause_comment(api):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    url = f'/api/runs/{run["id"]}'
    overridden = client.patch(f'{url}/clauses/new-amendment', json=request_body(
        run, recommendation='escalate', rationale='Please review the proposed cap.',
    ))
    assert overridden.status_code == 200
    run = app.state.store.get(run['id'])
    finish_review(run)
    run['reviewed'] = False
    run['summary'].update(stale=False, accepted=True, accepted_next_step='escalate')
    app.state.store.save(run)
    body = request_body(run, action='escalate', expected_summary_text=run['summary']['text'], submit_escalation=True)
    first = client.post(f'{url}/complete', json=body)
    assert first.status_code == 200
    packet, = first.json()['escalations']
    assert packet['clauses'][0]['counsel_comment'] == 'Please review the proposed cap.'
    assert packet['clauses'][0]['roles'] == ['GC']
    repeated = client.post(f'{url}/complete', json=body)
    assert repeated.status_code == 200
    assert repeated.json()['escalations'] == [packet]


@pytest.mark.parametrize('summary_change', ['stale', 'unaccepted', 'rewritten', 'different_next_step'])
def test_review_confirmation_rechecks_summary_before_submission(api, summary_change):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    run['reviewed'] = False
    expected_summary = run['summary']['text']
    run['summary'].update(
        text='A newer deal summary.' if summary_change == 'rewritten' else expected_summary,
        stale=summary_change == 'stale', accepted=summary_change != 'unaccepted',
        accepted_next_step='negotiate' if summary_change == 'different_next_step' else 'escalate',
    )
    app.state.store.save(run)

    denied = client.post(f'/api/runs/{run["id"]}/complete', json=request_body(
        run, action='escalate', reason='Request sign-off.', expected_summary_text=expected_summary, submit_escalation=True,
    ))
    assert denied.status_code == 409 and 'accept' in denied.json()['detail']
    state = app.state.store.get(run['id'])
    assert state['summary'] == run['summary']
    assert not state['reviewed'] and not state['escalations']


def test_review_and_escalation_are_rolled_back_if_saving_the_audit_fails(api, monkeypatch):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    run['reviewed'] = False
    run['summary']['accepted'] = True
    store = app.state.store
    store.save(run)
    insert_event = store._insert_event

    def fail_escalation_audit(db, record, actor, action, detail):
        if action == 'escalation_submitted':
            raise RuntimeError('Synthetic write failure.')
        insert_event(db, record, actor, action, detail)

    monkeypatch.setattr(store, '_insert_event', fail_escalation_audit)
    response = client.post(f'/api/runs/{run["id"]}/complete', json=request_body(
        run, action='escalate', reason='Review the submitted terms.',
        expected_summary_text=run['summary']['text'], submit_escalation=True,
        escalation_comments={'new-amendment':'Review the submitted terms.'},
    ))
    assert response.status_code == 500
    state = store.get(run['id'])
    assert not state['reviewed'] and not state['escalations'] and 'review_decision' not in state
    assert [event['action'] for event in store.events(run['id'])] == ['run_created']


def test_archived_matter_cannot_submit_an_escalation(api):
    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    run['reviewed'] = False
    run['summary']['accepted'] = True
    app.state.store.save(run)
    url = f'/api/runs/{run["id"]}'
    assert client.post(f'{url}/archive', json=request_body(run)).status_code == 200
    denied = client.post(f'{url}/complete', json=request_body(
        run, action='escalate', reason='Request sign-off.', expected_summary_text=run['summary']['text'],
        submit_escalation=True,
    ))
    assert denied.status_code == 409 and 'Restore' in denied.json()['detail']
    assert not app.state.store.get(run['id'])['reviewed']
    assert client.get(f'{url}').json()['escalations'] == []
    assert client.post(f'{url}/escalations', json=request_body(run)).status_code == 409


def test_view_record_does_not_allow_confirmation_by_wrong_role(api):
    client,app,_=api
    run=seed(app)
    for evidence_id in run['clauses'][0]['amendment']['evidence_ids']:
        assert client.post(f'/api/runs/{run["id"]}/evidence/{evidence_id}/view',
                           json=request_body(run,actor_id='gc-demo')).status_code == 200
    assert app.state.store.get(run['id'])['viewed_evidence_ids'] == []
    response=client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm',
                         json=request_body(run,actor_id='gc-demo'))
    assert response.status_code == 409
    assert not app.state.store.get(run['id'])['clauses'][0]['confirmed']


def test_document_open_covers_evidence_without_recording_a_passage_view(api):
    client, app, _ = api
    run = seed(app)
    url = f'/api/runs/{run["id"]}/evidence/fixture-source/view'
    opened = client.post(url, json=request_body(run, whole_document=True))
    assert opened.status_code == 200
    assert 'fixture-source' in opened.json()['document_covered_evidence_ids']
    assert opened.json()['viewed_evidence_ids'] == []

    cited = client.post(url, json=request_body(run))
    assert cited.status_code == 200
    assert cited.json()['viewed_evidence_ids'] == ['fixture-source']
    actions = [event['action'] for event in app.state.store.events(run['id'])]
    assert actions.count('document_opened') == 1
    assert actions.count('evidence_viewed') == 1


def test_only_counsel_can_start_a_ready_review_and_the_event_is_idempotent(api):
    client, app, _ = api
    run = seed(app)
    url = f'/api/runs/{run["id"]}'
    assert client.get(url).json()['matter_status'] == 'ready_for_review'
    assert client.post(url + '/review/start', json=request_body(run, actor_id='gc-demo')).status_code == 409
    run['status'] = 'validating'
    app.state.store.save(run)
    assert client.get(url).json()['matter_status'] == 'processing'
    assert client.post(url + '/review/start', json=request_body(run)).status_code == 409

    run['status'] = 'ready'
    app.state.store.save(run)
    for _ in range(2):
        result = client.post(url + '/review/start', json=request_body(run))
        assert result.status_code == 200
        assert result.json()['matter_status'] == 'in_progress'
        assert not result.json()['reviewed']
    assert client.get(url).json()['matter_status'] == 'in_progress'
    assert sum(event['action'] == 'review_started' for event in app.state.store.events(run['id'])) == 1


def test_unknown_identity_is_rejected_without_mutating_state(api):
    client,app,_=api
    run=seed(app)
    response=client.post(f'/api/runs/{run["id"]}/evidence/fixture-source/view',
                         json=request_body(run,actor_id='unknown-person'))
    assert response.status_code == 409
    assert not app.state.store.get(run['id'])['viewed_evidence_ids']


def test_role_and_version_denials_are_recorded_in_history(api):
    client,app,_=api
    run=seed(app)
    decision = {'action':'negotiate','reason':'Clarify the scope before proceeding.'}
    for body in [request_body(run,actor_id='gc-demo',**decision), request_body(run,expected_version=999,**decision)]:
        response=client.post(f'/api/runs/{run["id"]}/complete',json=body)
        assert response.status_code == 409
    events=app.state.store.events(run['id'])
    assert sum(event['action']=='action_blocked' for event in events) == 2


def test_sources_are_manifest_scoped_and_return_original_bytes(api):
    client,app,settings=api
    run=seed(app)
    path=add_source(app,settings,run)
    response=client.get(f'/api/runs/{run["id"]}/sources/attachment')
    assert response.status_code == 200
    assert response.content == path.read_bytes()
    assert response.headers['content-type'].startswith('image/png')
    assert client.get(f'/api/runs/{run["id"]}/sources/not-in-manifest').status_code == 404


@pytest.mark.parametrize('status',['complete','partial'])
def test_changed_original_blocks_source_read_confirmation_and_export(api,status):
    client,app,settings=api
    run=seed(app)
    path=add_source(app,settings,run,status)
    finish_review(run)
    app.state.store.save(run)
    path.write_bytes(path.read_bytes()+b'changed-source')
    assert client.get(f'/api/runs/{run["id"]}/sources/attachment').status_code == 409
    assert client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm',
                       json=request_body(run)).status_code == 409
    assert client.get(f'/api/runs/{run["id"]}/export.xlsx').status_code == 409


def test_traversal_reference_is_not_served_even_if_present_in_saved_manifest(api):
    client,app,settings=api
    run=seed(app)
    outside=settings.root/'outside.png'
    outside.write_bytes(b'outside')
    run['documents']=[{'id':'outside','filename':'../outside.png','type':'image','status':'complete',
                       'source_hash':sha256(outside.read_bytes()).hexdigest()}]
    app.state.store.save(run)
    assert client.get(f'/api/runs/{run["id"]}/sources/outside').status_code == 409


def test_missing_policy_source_reports_review_conflict_not_server_error(api):
    client,app,settings=api
    run=seed(app)
    settings.playbook_path.unlink()
    response=client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm',json=request_body(run))
    assert response.status_code == 409


@pytest.mark.parametrize('suffix,method,body',[
    ('summary','put',{'text':'This is not a completed assessment.'}),
    ('summary/refresh','post',{}),
])
def test_summary_actions_require_a_ready_assessment(api,monkeypatch,suffix,method,body):
    client,app,_=api
    run=seed(app)
    run.update(status='needs_configuration',clauses=[])
    app.state.store.save(run)
    called=[]
    monkeypatch.setattr('backend.app.main.refresh_summary',lambda *args:called.append(True))
    response=getattr(client,method)(f'/api/runs/{run["id"]}/{suffix}',json=request_body(run,**body))
    assert response.status_code == 409
    assert not called


def test_whitespace_summary_is_not_saved_as_valid_text(api):
    client,app,_=api
    run=seed(app)
    response=client.put(f'/api/runs/{run["id"]}/summary',json=request_body(run,text='   '))
    assert response.status_code in {409, 422}
    assert app.state.store.get(run['id'])['summary']['text'].strip()


def test_whitespace_run_title_is_rejected_before_work_is_queued(api,monkeypatch):
    client,app,_=api
    calls=[]
    monkeypatch.setattr(app.state.worker,'submit',lambda *args:calls.append(args))
    response=client.post('/api/runs',json={'title':'   ','matter':{'matter_id':'ANY-NEW-ID',
        'merchant':{'legal_name':'New merchant'},'deal':{},'redlines':[],'documents':[]}})
    assert response.status_code == 422
    assert not calls


def test_run_creation_retains_explicit_current_date_without_calling_model(api,monkeypatch):
    client,app,_=api
    calls=[]
    monkeypatch.setattr(app.state.worker,'submit',lambda *args:calls.append(args))
    response=client.post('/api/runs',json={'title':'New matter','current_date':'2027-02-01',
        'matter':{'matter_id':'ANY-NEW-ID','merchant':{'legal_name':'New merchant'},'deal':{},
                  'redlines':[],'documents':[]}})
    assert response.status_code == 201
    assert response.json()['current_date'] == '2027-02-01'
    assert len(calls)==1


def test_supporting_upload_preserves_registry_inputs_and_is_scoped_to_the_run(api, monkeypatch):
    from backend.app.model_client import ModelError

    client, app, settings = api
    (settings.root / 'matters.json').write_bytes((ROOT / 'matters.json').read_bytes())
    # Exercise the default layout, where private upload storage sits under the input root.
    settings.input_root = settings.root
    jobs = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: jobs.append(args))

    def no_model(*args, **kwargs):
        raise ModelError('Model disabled for this test.', 'needs_configuration')

    monkeypatch.setattr('backend.app.model_client.generate', no_model)
    registry = client.get('/api/matters').json()[0]
    content = next((ROOT / 'data').glob('M-002*.docx')).read_bytes()
    response = client.post('/api/runs/with-supporting-documents', headers={'X-Verity-Upload': '1'},
                           data={'title': 'Supporting evidence', 'matter_id': registry['matter_id'],
                                 'actor_id': 'counsel-demo'},
                           files={'files': ('Prior agreement.docx', content)})
    assert response.status_code == 201, response.text
    run_id = response.json()['id']
    (process, *args), = jobs
    process(*args)
    run = app.state.store.get(run_id)
    assert run['matter']['cover_note'] == registry['cover_note']
    assert [item['clause_ref'] for item in run['amendments']] == [item['clause_ref'] for item in registry['redlines']]
    row, = run['matter']['documents']
    assert row['role'] == row['bucket'] == 'supporting'
    source_id = row['document_id']
    assert any(item['source_id'] == source_id for item in run['evidence'])
    original = client.get(f'/api/runs/{run_id}/sources/{source_id}')
    assert original.status_code == 200 and original.content == content
    assert original.headers['content-disposition'].startswith('attachment;')

    other = seed(app)
    assert client.get(f'/api/runs/{other["id"]}/sources/{source_id}').status_code == 404
    # A general manifest may refer only to its own uploaded sources.
    for path in (row['filename'], f'state/uploads/{run_id}/{row["filename"].split("/", 1)[1]}'):
        other['documents'] = [{**run['documents'][0], 'filename': path}]
        app.state.store.save(other)
        assert client.get(f'/api/runs/{other["id"]}/sources/{source_id}').status_code == 409


def test_original_pdf_preview_renders_requested_page_with_source_checks(api):
    client, app, settings = api
    run = seed(app)
    path = settings.input_root / 'order-form.pdf'
    content = (ROOT / 'data/M-004_Northmere_Order_Form.pdf').read_bytes()
    path.write_bytes(content)
    run['documents'] = [{'id': 'order-form', 'filename': path.name,
                         'source_hash': sha256(content).hexdigest()}]
    app.state.store.save(run)
    source = f'/api/runs/{run["id"]}/sources/order-form'

    first = client.get(f'{source}/pages/1')
    second = client.get(f'{source}/pages/2')
    assert first.status_code == second.status_code == 200
    assert first.headers['content-type'] == 'image/png'
    assert first.headers['x-pdf-page-count'] == second.headers['x-pdf-page-count'] == '2'
    assert first.content.startswith(b'\x89PNG\r\n\x1a\n') and first.content != second.content
    assert client.get(source).content == content
    assert client.get(f'{source}/pages/3').status_code == 404
    other = seed(app)
    assert client.get(f'/api/runs/{other["id"]}/sources/order-form/pages/1').status_code == 404
    path.write_bytes(b'%PDF-Changed')
    assert client.get(f'{source}/pages/1').status_code == 409


def test_original_pdf_highlights_only_requested_evidence_on_that_page(api):
    import pypdfium2

    client, app, settings = api
    run = seed(app)
    path = settings.input_root / 'order-form.pdf'
    content = (ROOT / 'data/M-004_Northmere_Order_Form.pdf').read_bytes()
    path.write_bytes(content)
    with pypdfium2.PdfDocument(path) as pdf:
        width, height = pdf.get_page_size(0)
    run['documents'] = [{'id': 'order-form', 'filename': path.name,
                         'source_hash': sha256(content).hexdigest()}]
    block = {'source_id': 'order-form', 'page': 1, 'bbox': [width*.1, height*.8, width*.9, height*.75],
             'bbox_origin': 'BOTTOMLEFT'}
    run['evidence'].extend([
        {**block, 'id': 'selected'},
        {**block, 'id': 'also-selected', 'bbox': [width*.2, height*.3, width*.6, height*.4], 'bbox_origin': 'TOPLEFT'},
        {**block, 'id': 'uncited'},
        {**block, 'id': 'other-page', 'page': 2},
        {**block, 'id': 'other-document', 'source_id': 'different'},
    ])
    app.state.store.save(run)

    page = f'/api/runs/{run["id"]}/sources/order-form/pages/1'
    response = client.get(page, params={'highlights': 'selected,also-selected,other-page,other-document'})
    assert response.status_code == 200
    boxes = loads(response.headers['x-pdf-highlights'])
    assert len(boxes) == 2
    assert boxes[0] == pytest.approx([.1, .2, .9, .25])
    assert boxes[1] == pytest.approx([.2, .3, .6, .4])
    assert loads(client.get(page).headers['x-pdf-highlights']) == []


@pytest.mark.parametrize('actor_id, header, filename, expected', [
    ('counsel-demo', False, 'valid.pdf', 403),
    ('gc-demo', True, 'valid.pdf', 409),
    ('counsel-demo', True, '../valid.pdf', 422),
    ('counsel-demo', True, 'script.html', 415),
    ('counsel-demo', True, 'invalid.pdf', 422),
])
def test_rejected_upload_creates_no_run_or_files(api, monkeypatch, actor_id, header, filename, expected):
    client, app, settings = api
    (settings.root / 'matters.json').write_bytes((ROOT / 'matters.json').read_bytes())
    jobs = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: jobs.append(args))
    response = client.post('/api/runs/with-supporting-documents',
                           headers={'X-Verity-Upload': '1'} if header else {},
                           data={'title': 'Supporting evidence', 'matter_id': 'M-001', 'actor_id': actor_id},
                           files={'files': (filename, b'invalid content')})
    assert response.status_code == expected, response.text
    assert not jobs and not app.state.store.list()
    assert not list((settings.state_dir / 'uploads').glob('*'))


def test_upload_body_is_bounded_before_saving(api, monkeypatch):
    client, app, settings = api
    monkeypatch.setattr('backend.app.uploads.MAX_UPLOAD_BYTES', 64)
    monkeypatch.setattr('backend.app.uploads.FORM_OVERHEAD', 0)
    response = client.post('/api/runs/with-supporting-documents', headers={'X-Verity-Upload': '1'},
                           files={'files': ('large.pdf', b'X' * 300)})
    assert response.status_code == 413
    assert not app.state.store.list() and not (settings.state_dir / 'uploads').exists()


def test_upload_batch_with_invalid_file_keeps_no_originals(api, monkeypatch):
    client, app, settings = api
    (settings.root / 'matters.json').write_bytes((ROOT / 'matters.json').read_bytes())
    jobs = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: jobs.append(args))
    pdf = (ROOT / 'data/M-004_Northmere_Order_Form.pdf').read_bytes()
    response = client.post('/api/runs/with-supporting-documents', headers={'X-Verity-Upload': '1'},
                           data={'title': 'Upload batch', 'matter_id': 'M-001', 'actor_id': 'counsel-demo'},
                           files=[('files', ('Order form.pdf', pdf)), ('files', ('Broken.pdf', b'%PDF-broken'))])
    assert response.status_code == 422
    assert 'Broken.pdf' in response.json()['detail']
    assert not jobs and not app.state.store.list()
    assert not list((settings.state_dir / 'uploads').iterdir())


def test_summary_generation_preserves_views_recorded_during_model_call(api,monkeypatch):
    client,app,_=api
    run=seed(app)
    def fake_generate(*args,**kwargs):
        latest=app.state.store.get(run['id'])
        latest['viewed_evidence_ids'].append('view-recorded-during-generation')
        app.state.store.save(latest)
        return {'text':'Current position remains unchanged. There are no new findings. Counsel should review the update.',
                'evidence_ids':['fixture-source']},{'model':'test-fixture','task':'summary'}
    monkeypatch.setattr('backend.app.model_client.generate',fake_generate)
    response=client.post(f'/api/runs/{run["id"]}/summary/refresh',json=request_body(run))
    assert response.status_code == 200
    assert 'view-recorded-during-generation' in app.state.store.get(run['id'])['viewed_evidence_ids']


def test_summary_generation_cannot_overwrite_a_concurrent_decision_change(api,monkeypatch):
    client,app,_=api
    run=seed(app)
    def fake_generate(*args,**kwargs):
        latest=app.state.store.get(run['id'])
        latest['version']+=1
        latest['clauses'][0]['assessment']['recommendation']='counter'
        latest['clauses'][0]['assessment']['counter_language']='Original wording.'
        latest['summary']['stale']=True
        app.state.store.save(latest)
        return {'text':'Old position is acceptable. No issues remain. Counsel can use this update.',
                'evidence_ids':['fixture-source']},{'model':'test-fixture','task':'summary'}
    monkeypatch.setattr('backend.app.model_client.generate',fake_generate)
    response=client.post(f'/api/runs/{run["id"]}/summary/refresh',json=request_body(run))
    assert response.status_code == 409
    saved=app.state.store.get(run['id'])
    assert saved['version']==2
    assert saved['clauses'][0]['assessment']['recommendation']=='counter'
    assert saved['summary']['stale']


def test_summary_generation_cannot_overwrite_a_concurrent_user_summary_edit(api,monkeypatch):
    client,app,_=api
    run=seed(app)
    def fake_generate(*args,**kwargs):
        latest=app.state.store.get(run['id'])
        latest['summary'].update(text='User edit must be preserved.',edited=True,stale=False)
        app.state.store.save(latest)
        return {'text':'AI text for the old snapshot. No changes were considered. This must not replace a user edit.',
                'evidence_ids':['fixture-source']},{'model':'test-fixture','task':'summary'}
    monkeypatch.setattr('backend.app.model_client.generate',fake_generate)
    response=client.post(f'/api/runs/{run["id"]}/summary/refresh',json=request_body(run))
    assert response.status_code == 409
    assert app.state.store.get(run['id'])['summary']['text']=='User edit must be preserved.'


def test_summary_regeneration_keeps_counsel_copy_separate_from_ai_draft(api, monkeypatch):
    client, app, _ = api
    run = seed(app)
    run['summary'].update(text='Counsel’s saved summary.', edited=True)
    app.state.store.save(run)
    draft = {
        'text': 'Counsel has reviewed the proposed terms. The terms are accepted. Confirm timing with the merchant.',
        'evidence_ids': ['fixture-source'],
    }
    monkeypatch.setattr('backend.app.model_client.generate', lambda *a, **kw: (draft, {'task': 'summary'}))

    response = client.post(f'/api/runs/{run["id"]}/summary/refresh', json=request_body(run))

    assert response.status_code == 200
    summary = app.state.store.get(run['id'])['summary']
    assert summary == {**run['summary'], 'ai_draft': draft}


def test_retry_cannot_replace_an_edited_ready_summary(api, monkeypatch):
    client, app, _ = api
    run = seed(app)
    run['summary'].update(text='Counsel edited this summary.', edited=True)
    app.state.store.save(run)
    submissions = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: submissions.append(args))
    response = client.post(f'/api/runs/{run["id"]}/retry', json=request_body(run))
    assert response.status_code == 409
    assert not submissions
    assert app.state.store.get(run['id'])['summary']['text'] == 'Counsel edited this summary.'


def test_lifecycle_is_explicit_versioned_user_record_and_signed_is_read_only(api):
    from backend.app.models import Evidence
    client, app, _ = api
    run = seed(app)
    finish_review(run)
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    app.state.store.save(run)
    endpoint = f'/api/runs/{run["id"]}/lifecycle'
    assert client.post(endpoint, json=request_body(run, status='signed')).status_code == 409
    for status in ['negotiated', 'signed']:
        response = client.post(endpoint, json=request_body(run, status=status))
        assert response.status_code == 200
        assert response.json()['matter_status'] == status
        assert response.json()['version'] == run['version']
    assert client.get('/api/runs').json()[0]['matter_status'] == 'signed'
    assert client.put(f'/api/runs/{run["id"]}/summary',
                      json=request_body(run, text='Changed signed summary.')).status_code == 409
    assert client.post(f'/api/runs/{run["id"]}/evidence/fixture-source/view',
                       json=request_body(run)).status_code == 200
    assert client.get(f'/api/runs/{run["id"]}/export.xlsx').status_code == 200
    actions = app.state.store.events(run['id'])
    assert [(event['action'], event['actor_id']) for event in actions
            if event['action'].startswith('matter_')] == [
                ('matter_negotiated', 'counsel-demo'), ('matter_signed', 'counsel-demo')]


@pytest.mark.parametrize('case', ['role', 'version', 'source', 'unreviewed', 'summary', 'pending'])
def test_lifecycle_api_rejects_premature_or_unauthorised_status(api, case):
    client, app, settings = api
    run = seed(app)
    finish_review(run)
    body = request_body(run, status='negotiated')
    if case == 'role':
        body['actor_id'] = 'gc-demo'
    elif case == 'version':
        body['expected_version'] = 99
    elif case == 'source':
        path = add_source(app, settings, run)
        path.write_bytes(b'Changed source')
    elif case == 'unreviewed':
        run['reviewed'] = False
    elif case == 'summary':
        run['summary']['stale'] = True
    else:
        run['clauses'][0]['assessment'].update(recommendation='escalate', approval_roles=['GC'])
    app.state.store.save(run)
    response = client.post(f'/api/runs/{run["id"]}/lifecycle', json=body)
    assert response.status_code == 409
    assert app.state.store.get(run['id']).get('lifecycle', 'in_progress') == 'in_progress'


def test_summary_finishing_after_signed_cannot_change_immutable_review(api, monkeypatch):
    client, app, _ = api
    run = seed(app)
    finish_review(run)
    run['lifecycle'] = 'negotiated'
    app.state.store.save(run)
    def fake_generate(*args, **kwargs):
        latest = app.state.store.get(run['id'])
        latest['lifecycle'] = 'signed'
        app.state.store.save(latest)
        return {'text':'Synthetic generated update. No new facts appear. Review remains unchanged.',
                'evidence_ids':['fixture-source']}, {'model':'test-fixture', 'task':'summary'}
    monkeypatch.setattr('backend.app.model_client.generate', fake_generate)
    response = client.post(f'/api/runs/{run["id"]}/summary/refresh', json=request_body(run))
    assert response.status_code == 409
    saved = app.state.store.get(run['id'])
    assert saved['lifecycle'] == 'signed' and saved['summary'] == run['summary']


def test_new_run_can_be_queued_while_another_is_processing(api, monkeypatch):
    client, app, _ = api
    submitted = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: submitted.append(args))
    matter = {'matter_id': 'fresh-input', 'merchant': {'legal_name': 'New merchant'}, 'deal': {}}
    first = client.post('/api/runs', json={'title': 'First review', 'matter': matter})
    assert first.status_code == 201
    active = app.state.store.get(first.json()['id'])
    active['status'] = 'assessing'
    app.state.store.save(active)
    second = client.post('/api/runs', json={'title': 'Second review', 'matter': matter})
    assert second.status_code == 201
    assert second.json()['id'] != first.json()['id']
    assert len(submitted) == 2
    assert app.state.store.get(first.json()['id'])['status'] == 'assessing'
    assert second.json()['status'] == 'queued'
    assert len(client.get('/api/runs').json()) == 2


@pytest.mark.parametrize('state', ['queued', 'assessing', 'signed'])
def test_archive_and_restore_preserve_processing_or_signed_review(api, state):
    client, app, _ = api
    run = seed(app)
    if state == 'signed':
        finish_review(run)
        run['lifecycle'] = 'signed'
    else:
        run.update(status=state, stage='Synthetic active processing')
    app.state.store.save(run)
    original_version = run['version']
    response = client.post(f'/api/runs/{run["id"]}/archive', json=request_body(run))
    assert response.status_code == 200
    archived = response.json()
    assert archived['archived'] and archived['archived_at']
    assert archived['status'] == run['status'] and archived['version'] == original_version
    assert archived['clauses'] and archived['matter_status'] == ('signed' if state == 'signed' else 'processing')
    assert not client.get('/api/runs').json()
    included = client.get('/api/runs?include_archived=true').json()
    assert len(included) == 1 and included[0]['archived']
    assert client.get(f'/api/runs/{run["id"]}').json()['archived']
    restored = client.post(f'/api/runs/{run["id"]}/restore', json=request_body(run))
    assert restored.status_code == 200
    assert not restored.json()['archived'] and restored.json()['archived_at'] is None
    assert len(client.get('/api/runs').json()) == 1
    assert restored.json()['version'] == original_version
    actions = app.state.store.events(run['id'])
    assert [event['action'] for event in actions if event['action'] in {'run_archived', 'run_restored'}] == ['run_archived', 'run_restored']


@pytest.mark.parametrize('operation', ['archive', 'restore'])
@pytest.mark.parametrize('denial', ['role', 'specialist', 'unknown_actor', 'version'])
def test_archive_routes_enforce_identity_and_review_version(api, operation, denial):
    client, app, _ = api
    run = seed(app)
    if operation == 'restore':
        app.state.store.set_archived(run['id'], True)
    body = request_body(run)
    if denial == 'role':
        body['actor_id'] = 'gc-demo'
    elif denial == 'specialist':
        body['actor_id'] = 'fin-demo'
    elif denial == 'unknown_actor':
        body['actor_id'] = 'unknown-identity'
    else:
        body['expected_version'] += 1
    response = client.post(f'/api/runs/{run["id"]}/{operation}', json=body)
    assert response.status_code == 409
    assert app.state.store.get(run['id'])['archived'] == (operation == 'restore')
    assert app.state.store.events(run['id'])[-1]['action'] == 'action_blocked'


def test_visibility_survives_restart_and_stale_worker_snapshots(api):
    from backend.app.store import Store
    client, app, settings = api
    run = seed(app)
    stale_worker_snapshot = app.state.store.get(run['id'])
    assert not stale_worker_snapshot['archived']
    assert client.post(f'/api/runs/{run["id"]}/archive', json=request_body(run)).status_code == 200
    stale_worker_snapshot.update(status='validating', stage='Worker progressed after archive')
    app.state.store.save(stale_worker_snapshot)
    reopened = Store(settings.state_dir / 'reviews.sqlite3')
    archived = reopened.get(run['id'])
    assert archived['archived'] and archived['archived_at']
    assert archived['status'] == 'validating'
    assert client.post(f'/api/runs/{run["id"]}/restore', json=request_body(run)).status_code == 200
    reopened.save(archived)  # An older archived snapshot cannot undo restore either.
    restored = app.state.store.get(run['id'])
    assert not restored['archived'] and restored['archived_at'] is None
    assert restored['clauses'] == run['clauses']


def test_run_list_omits_only_archived_records(api):
    client, app, _ = api
    visible, hidden = seed(app), seed(app)
    app.state.store.set_archived(hidden['id'], True)
    assert [item['id'] for item in client.get('/api/runs').json()] == [visible['id']]
    all_runs = client.get('/api/runs?include_archived=true').json()
    assert {item['id'] for item in all_runs} == {visible['id'], hidden['id']}
    assert all('archived' in item and 'archived_at' in item for item in all_runs)


def test_general_counsel_cannot_create_a_run_while_another_is_processing(api, monkeypatch):
    client, app, _ = api
    active = seed(app)
    active.update(status='assessing', stage='Existing review in progress')
    app.state.store.save(active)
    queued = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: queued.append(args))
    response = client.post('/api/runs', json={
        'title':'General Counsel new review', 'actor_id':'gc-demo',
        'matter':{'matter_id':'new-independent-matter', 'merchant':{'legal_name':'Fresh merchant'}, 'deal':{}}})
    assert response.status_code == 409
    assert not queued
    assert app.state.store.get(active['id'])['status'] == 'assessing'
    assert len(client.get('/api/runs').json()) == 1


@pytest.mark.parametrize('state', ['assessing', 'signed'])
def test_general_counsel_cannot_archive_or_restore_active_or_signed_reviews(api, state):
    client, app, _ = api
    run = seed(app)
    if state == 'signed':
        finish_review(run)
        run['lifecycle'] = 'signed'
    else:
        run['status'] = state
    app.state.store.save(run)
    for route, archived in [('archive', True), ('restore', False)]:
        app.state.store.set_archived(run['id'], not archived)
        response = client.post(f'/api/runs/{run["id"]}/{route}',
                               json=request_body(run, actor_id='gc-demo'))
        assert response.status_code == 409
        saved = app.state.store.get(run['id'])
        assert saved['archived'] == (not archived)
        assert saved['version'] == run['version'] and saved['clauses'] == run['clauses']
    events = app.state.store.events(run['id'])
    assert not any(event['action'] in {'run_archived','run_restored'} for event in events)


@pytest.mark.parametrize('actor_id', ['fin-demo', 'unknown-person'])
def test_specialists_and_unknown_identities_cannot_start_new_runs(api, monkeypatch, actor_id):
    client, app, _ = api
    queued = []
    monkeypatch.setattr(app.state.worker, 'submit', lambda *args: queued.append(args))
    response = client.post('/api/runs', json={
        'title':'Unpermitted new review', 'actor_id':actor_id,
        'matter':{'matter_id':'unused', 'merchant':{'legal_name':'Synthetic'}, 'deal':{}}})
    assert response.status_code == 409
    assert not queued and not app.state.store.list()


@pytest.mark.parametrize('decision', ['decline', 'return'])
def test_returned_matter_requires_a_comment_and_cannot_bypass_review(api, decision):
    client, app, _ = api
    run = seed(app,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    app.state.store.save(run)
    endpoint = f'/api/runs/{run["id"]}/escalations'
    assert client.post(endpoint, json=request_body(run, escalation_comments={})).status_code == 409
    submitted = client.post(endpoint, json=request_body(
        run, escalation_comments={'new-amendment':'Please review the proposed exception.'},
    ))
    assert submitted.status_code == 200
    packet = submitted.json()['escalations'][-1]
    assert packet['clauses'][0]['counsel_comment'] == 'Please review the proposed exception.'
    for citation in packet['clauses'][0]['citations']:
        response = client.post(f'/api/runs/{run["id"]}/evidence/{citation["evidence_id"]}/view',
                               json=request_body(run,actor_id='gc-demo'))
        assert response.status_code == 200
    endpoint = f'/api/runs/{run["id"]}/escalations/{packet["id"]}/decisions'
    body = {'amendment_id':'new-amendment','actor_id':'gc-demo','decision':decision}
    for comment in ({}, {'reason':'   '}):
        assert client.post(endpoint, json={**body, **comment}).status_code == 422
    reason = 'The proposed exception is outside our position.'
    response = client.post(endpoint, json={**body, 'reason':reason})
    assert response.status_code == 200
    assert response.json()['matter_status'] == 'returned'
    assert response.json()['escalations'][-1]['clauses'][0]['decisions']['GC']['reason'] == reason
    assert client.get(f'/api/runs/{run["id"]}').json()['matter_status'] == 'returned'
    assert client.get('/api/runs').json()[0]['matter_status'] == 'returned'
    assert client.post(f'/api/runs/{run["id"]}/complete',json=request_body(run,action='negotiate',
        reason='Awaiting revised terms.')).status_code == 409
    assert client.get(f'/api/runs/{run["id"]}/export.xlsx').status_code == 409


def test_summary_refresh_cannot_miss_second_joint_signoff_when_summary_already_stale(api, monkeypatch):
    from backend.app.models import EscalationDecision
    from backend.app.workflow import decide_escalation, submit_escalation
    from tests.test_workflow import open_submission_evidence
    client, app, _ = api
    run = seed(app,action='escalate',classification='within_fallback',roles=['CR','FIN'],
               policy_ref='PB-06',fallback_id='PB-06-B')
    finish_review(run)
    packet = submit_escalation(run,'counsel-demo')
    for actor_id in ['cr-demo','fin-demo']:
        open_submission_evidence(run,actor_id)
    decide_escalation(run,packet['id'],EscalationDecision(
        amendment_id='new-amendment',actor_id='cr-demo',decision='approve',reason='Credit Risk approved.'))
    app.state.store.save(run)
    assert run['summary']['stale']
    previous_summary = run['summary'].copy()
    def fake_generate(*args,**kwargs):
        latest = app.state.store.get(run['id'])
        decide_escalation(latest,packet['id'],EscalationDecision(
            amendment_id='new-amendment',actor_id='fin-demo',decision='approve',reason='Finance approved.'))
        assert latest['version'] == run['version'] and latest['summary'] == previous_summary
        app.state.store.save(latest)
        return {'text':'Finance approval is pending. Credit Risk has approved the terms. Wait for Finance before proceeding.',
                'evidence_ids':['fixture-source']},{'model':'test-fixture','task':'summary'}
    monkeypatch.setattr('backend.app.model_client.generate',fake_generate)
    response = client.post(f'/api/runs/{run["id"]}/summary/refresh',json=request_body(run))
    assert response.status_code == 409
    saved = app.state.store.get(run['id'])
    assert saved['summary'] == previous_summary
    assert saved['escalations'][0]['clauses'][0]['decisions']['FIN']['decision'] == 'approve'


@pytest.mark.parametrize('roles,reviewer,next_step', [
    (['GC'], 'gc-demo', 'ready_to_sign'),
    (['CR', 'FIN'], 'cr-demo', 'escalate'),
])
def test_manual_summary_rechecks_same_version_signoffs(api, roles, reviewer, next_step):
    from backend.app.workflow import submit_escalation
    from tests.test_workflow import open_submission_evidence

    client, app, _ = api
    run = seed(app, action='escalate', classification='outside_playbook', roles=roles,
               policy_ref='PB-01' if roles == ['GC'] else 'PB-06')
    finish_review(run)
    packet = submit_escalation(run, 'counsel-demo')
    open_submission_evidence(run, reviewer)
    app.state.store.save(run)
    url = f'/api/runs/{run["id"]}'
    approved = client.post(f'{url}/escalations/{packet["id"]}/decisions', json={
        'amendment_id': 'new-amendment', 'actor_id': reviewer, 'decision': 'approve',
        'reason': 'The submitted terms are acceptable.',
    })
    assert approved.status_code == 200
    assert approved.json()['version'] == run['version']
    assert approved.json()['next_step'] == next_step

    blocked = client.put(f'{url}/summary', json=request_body(
        run, text='Approval is still outstanding.', next_step='escalate', expected_sign_off_count=0,
    ))
    assert blocked.status_code == 409
    assert 'escalation decision changed' in blocked.json()['detail']
    unchanged = client.get(url).json()
    assert unchanged['summary']['stale'] and unchanged['summary']['text'] == run['summary']['text']
    assert not unchanged['can_export']

    saved = client.put(f'{url}/summary', json=request_body(
        run, text='Counsel has reviewed the recorded decision.', next_step=next_step, expected_sign_off_count=1,
    ))
    assert saved.status_code == 200
    assert saved.json()['summary']['accepted_next_step'] == next_step
    assert saved.json()['can_export']


def test_export_handles_pasted_line_breaks_in_the_saved_summary(api):
    from io import BytesIO
    from openpyxl import load_workbook

    client, app, _ = api
    run = seed(app)
    finish_review(run)
    app.state.store.save(run)
    url = f'/api/runs/{run["id"]}'
    text = 'The cap is €2 million.\vReview is complete.\fSign\x01 the terms.'
    saved = client.put(f'{url}/summary', json=request_body(run, text=text))
    assert saved.status_code == 200
    assert saved.json()['summary']['text'] == text

    response = client.get(f'{url}/export.xlsx')
    assert response.status_code == 200
    book = load_workbook(BytesIO(response.content), read_only=True)
    try:
        assert 'The cap is €2 million.\nReview is complete.\nSign the terms.' in [
            row[0] for row in book['Deal summary'].values
        ]
    finally:
        book.close()


@pytest.mark.parametrize('action', ['override','decision','disposition_reason','disposition_owner'])
def test_blank_required_user_reasons_and_resolution_owner_are_rejected_before_state_changes(api, action):
    from backend.app.workflow import submit_escalation
    client, app, _ = api
    run = seed(app,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    body = request_body(run)
    method = 'POST'
    if action == 'override':
        route = '/clauses/new-amendment'
        method = 'PATCH'
        body.update(recommendation='counter',rationale=' \n\t ',counter_language='Original wording.')
    elif action == 'decision':
        finish_review(run)
        packet = submit_escalation(run,'counsel-demo')
        route = f'/escalations/{packet["id"]}/decisions'
        body = {'actor_id':'gc-demo','amendment_id':'new-amendment','decision':'approve','reason':' \n\t '}
    else:
        run['issues'] = [{'id':'missing-source','source_id':'absent','message':'Missing supporting source.',
                          'blocking':True,'disposition':None,'owner':None}]
        route = '/issues/missing-source/disposition'
        body.update(reason='Ask for the missing source.',owner='Commercial Counsel')
        body['reason' if action == 'disposition_reason' else 'owner'] = ' \n\t '
    app.state.store.save(run)
    before = app.state.store.get(run['id'])
    response = client.request(method,f'/api/runs/{run["id"]}{route}',json=body)
    assert response.status_code == 422
    assert app.state.store.get(run['id']) == before


def test_recorded_signoff_reason_is_trimmed_at_the_api_boundary(api):
    from backend.app.workflow import submit_escalation
    from tests.test_workflow import open_submission_evidence
    client, app, _ = api
    run = seed(app,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    packet = submit_escalation(run,'counsel-demo')
    open_submission_evidence(run,'gc-demo')
    app.state.store.save(run)
    response = client.post(f'/api/runs/{run["id"]}/escalations/{packet["id"]}/decisions',json={
        'actor_id':'gc-demo','amendment_id':'new-amendment','decision':'approve','reason':'  Approved these terms.  '})
    assert response.status_code == 200
    assert response.json()['escalations'][0]['clauses'][0]['decisions']['GC']['reason'] == 'Approved these terms.'


def test_manual_sales_update_recovers_missing_generated_citations_from_validated_review(api, monkeypatch):
    client, app, _ = api
    run = seed(app)
    run['summary'].update(text='',evidence_ids=[],stale=True)
    app.state.store.save(run)
    def forbidden(*args,**kwargs):
        raise AssertionError('Manual summary recovery must not call a model')
    monkeypatch.setattr('backend.app.model_client.generate',forbidden)
    response = client.put(f'/api/runs/{run["id"]}/summary',json=request_body(run,
        text='The reviewed terms are acceptable. No additional approvals are needed. Confirm the remaining review steps.'))
    assert response.status_code == 200
    result = response.json()
    expected = {citation['evidence_id'] for citation in run['clauses'][0]['assessment']['citations']}
    assert set(result['summary']['evidence_ids']) == expected
    assert result['summary']['edited'] and not result['summary']['stale']
    assert not result['viewed_evidence_ids'] and not result['model_runs']
    assert app.state.store.events(run['id'])[-1]['action'] == 'summary_edited'


@pytest.mark.parametrize('missing_sources', ['empty','unknown'])
def test_manual_sales_update_requires_known_validated_review_sources(api, missing_sources):
    client, app, _ = api
    run = seed(app)
    run['clauses'][0]['assessment']['citations'] = ([] if missing_sources == 'empty' else [
        {'evidence_id':'not-in-this-run','quote':'Unknown source.'}])
    app.state.store.save(run)
    response = client.put(f'/api/runs/{run["id"]}/summary',json=request_body(run,text='A manually written update.'))
    assert response.status_code == 409
    assert app.state.store.get(run['id'])['summary'] == run['summary']
