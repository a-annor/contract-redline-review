"""Exercise real HTTP boundaries with synthetic stored states and no model network calls."""
from __future__ import annotations

from base64 import b64decode
from hashlib import sha256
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
        response=client.post(f'/api/runs/{run["id"]}/{suffix}',json=request_body(run))
        assert response.status_code == 409
    response=client.get(f'/api/runs/{run["id"]}/export.xlsx')
    assert response.status_code == 409
    assert not app.state.store.get(run['id'])['reviewed']
    actions=[event['action'] for event in app.state.store.events(run['id'])]
    assert actions.count('action_blocked') >= 2
    assert 'export_blocked' in actions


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
    for body in [request_body(run,actor_id='gc-demo'),request_body(run,expected_version=999)]:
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
    assert archived['clauses'] and archived['matter_status'] == ('signed' if state == 'signed' else 'in_progress')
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


def test_return_decision_exposes_returned_status_without_bypassing_review(api):
    client, app, _ = api
    run = seed(app,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    app.state.store.save(run)
    submitted = client.post(f'/api/runs/{run["id"]}/escalations',json=request_body(run))
    assert submitted.status_code == 200
    packet = submitted.json()['escalations'][-1]
    for citation in packet['clauses'][0]['citations']:
        response = client.post(f'/api/runs/{run["id"]}/evidence/{citation["evidence_id"]}/view',
                               json=request_body(run,actor_id='gc-demo'))
        assert response.status_code == 200
    response = client.post(f'/api/runs/{run["id"]}/escalations/{packet["id"]}/decisions',json={
        'amendment_id':'new-amendment','actor_id':'gc-demo','decision':'return',
        'reason':'Amend these terms before reconsideration.'})
    assert response.status_code == 200
    assert response.json()['matter_status'] == 'returned'
    assert client.get(f'/api/runs/{run["id"]}').json()['matter_status'] == 'returned'
    assert client.get('/api/runs').json()[0]['matter_status'] == 'returned'
    assert client.post(f'/api/runs/{run["id"]}/complete',json=request_body(run)).status_code == 409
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
