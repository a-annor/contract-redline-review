"""Document-version coverage is separate from actual passage views and confirmations."""
from copy import deepcopy

import pytest

from backend.app.document_review import (
    document_coverage, document_key, record_document_open,
)
from backend.app.store import Store
from backend.app.workflow import ACTORS, WorkflowError, confirm_clause, detail, gate
from tests.test_api import api, request_body, seed
from tests.test_workflow import ready_run


def two_clauses(store, **kwargs):
    run = ready_run(store, **kwargs)
    source = deepcopy(next(e for e in run['evidence'] if e['id'] == 'fixture-source'))
    source.update(id='second-passage',locator='clause 100.1',text='A second changed passage.')
    run['evidence'].append(source)
    second = deepcopy(run['clauses'][0])
    second['amendment'].update(id='second-amendment',clause_ref='100.1',evidence_ids=['second-passage'])
    for key in ['assessment','original_assessment']:
        second[key]['amendment_id'] = 'second-amendment'
        second[key]['citations'][0] = {'evidence_id':'second-passage','quote':source['text']}
    run['amendments'].append(second['amendment'])
    run['clauses'].append(second)
    return run


def open_required_documents(run, actor='counsel-demo'):
    record_document_open(run,'fixture-source',actor,ACTORS)
    policy = next(e for e in run['evidence'] if e['kind'] == 'policy')
    record_document_open(run,policy['id'],actor,ACTORS)


def test_cover_note_sources_gate_matter_completion_rather_than_clause_confirmation(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = ready_run(store)
    run['evidence'].append({
        'id': 'sales-email', 'source_id': 'email', 'kind': 'image',
        'locator': 'page 1', 'text': 'Sales gave an assurance.',
    })
    run['cover_note_assessment'] = 'The Sales assurance needs internal follow-up.'
    run['cover_note_citations'] = [{'evidence_id': 'sales-email', 'quote': 'Sales gave an assurance.'}]

    open_required_documents(run)
    confirm_clause(run, 'new-amendment')
    state = detail(run, store)
    assert 'sales-email' not in state['clauses'][0]['required_evidence_ids']
    assert state['document_progress'] == {'opened': 2, 'total': 3, 'available': True}
    assert state['blockers'] == ['Open the documents cited in the cover note.']
    assert not state['can_complete']
    run['reviewed'] = True
    assert detail(run, store)['review_complete']  # An existing completed review stays complete.
    run['reviewed'] = False
    record_document_open(run, 'sales-email', 'counsel-demo', ACTORS)
    assert detail(run, store)['can_complete']


def test_shared_document_covers_other_clauses_without_claiming_passage_views_or_confirmations(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = two_clauses(store)
    open_required_documents(run)
    state = detail(run,store)
    assert state['document_progress'] == {'opened':2,'total':2,'available':True}
    assert state['clauses'][0]['required_document_keys'] == state['clauses'][1]['required_document_keys']
    assert 'second-passage' in state['document_covered_evidence_ids']
    assert run['viewed_evidence_ids'] == [] and run.get('role_evidence_views',{}) == {}
    assert state['progress']['viewed'] == 0 and not any(c['confirmed'] for c in run['clauses'])
    assert gate(run)
    confirm_clause(run,'new-amendment')
    assert not run['clauses'][1]['confirmed']
    confirm_clause(run,'second-amendment')
    assert not gate(run)


def test_input_grouping_and_independent_source_ids_do_not_merge_same_filenames():
    evidence = [
        {'id':'metadata','kind':'metadata','source_id':'metadata','source_hash':'m','text':'Merchant'},
        {'id':'tracker','kind':'tracker','source_id':'tracker','source_hash':'t','text':'Amendment'},
        {'id':'cover','kind':'context','source_id':'cover_note','source_hash':'c','text':'Cover note'},
        {'id':'other','kind':'context','source_id':'other_context','source_hash':'o','text':'Other context'},
        {'id':'a','kind':'docx','source_id':'a','source_hash':'same','text':'Same text','filename':'same.docx'},
        {'id':'b','kind':'docx','source_id':'b','source_hash':'same','text':'Same text','filename':'same.docx'},
    ]
    run = {'evidence':evidence,'viewed_evidence_ids':[]}
    record_document_open(run,'metadata','counsel-demo',ACTORS)
    covered = document_coverage(run,ACTORS)['document_covered_evidence_ids']
    assert set(covered) == {'metadata','tracker','cover'}
    record_document_open(run,'a','counsel-demo',ACTORS)
    assert 'a' in document_coverage(run,ACTORS)['document_covered_evidence_ids']
    assert 'b' not in document_coverage(run,ACTORS)['document_covered_evidence_ids']
    assert document_key(evidence[3]) == 'document:other_context'


@pytest.mark.parametrize('field,value', [('source_hash','changed'),('text','Changed passage'),('id','new-passage-id')])
def test_any_changed_passage_invalidates_its_whole_document_version(tmp_path, field, value):
    run = two_clauses(Store(tmp_path/'review.sqlite3'))
    record_document_open(run,'fixture-source','counsel-demo',ACTORS)
    changed = next(e for e in run['evidence'] if e['id'] == 'second-passage')
    changed[field] = value
    assert 'fixture-source' not in document_coverage(run,ACTORS)['document_covered_evidence_ids']
    reopened = record_document_open(run,'fixture-source','counsel-demo',ACTORS)
    assert reopened and 'fixture-source' in document_coverage(run,ACTORS)['document_covered_evidence_ids']


def test_other_document_changes_do_not_invalidate_unchanged_opened_document(tmp_path):
    run = two_clauses(Store(tmp_path/'review.sqlite3'))
    record_document_open(run,'fixture-source','counsel-demo',ACTORS)
    next(e for e in run['evidence'] if e['kind'] == 'policy')['text'] += ' Updated policy text.'
    assert 'second-passage' in document_coverage(run,ACTORS)['document_covered_evidence_ids']


def test_document_opens_are_actor_and_run_scoped_and_survive_restart(tmp_path):
    path = tmp_path/'review.sqlite3'
    store = Store(path)
    run = two_clauses(store)
    record_document_open(run,'fixture-source','gc-demo',ACTORS)
    coverage = document_coverage(run,ACTORS)
    assert 'second-passage' in coverage['role_document_covered_evidence_ids']['gc-demo']
    assert not coverage['document_covered_evidence_ids']
    with pytest.raises(WorkflowError,match='required documents'):
        confirm_clause(run,'new-amendment')
    store.save(run)
    assert document_coverage(Store(path).get(run['id']),ACTORS) == coverage
    other = two_clauses(store)
    assert not document_coverage(other,ACTORS)['role_document_covered_evidence_ids']['gc-demo']


def test_legacy_read_coverage_is_read_only_and_first_click_migrates_all_actors(tmp_path):
    run = two_clauses(Store(tmp_path/'review.sqlite3'))
    policy = next(e for e in run['evidence'] if e['kind'] == 'policy')
    run['viewed_evidence_ids'] = ['fixture-source']
    run['role_evidence_views'] = {'gc-demo':[policy['id']]}
    before = deepcopy(run)
    coverage = document_coverage(run,ACTORS)
    assert 'second-passage' in coverage['document_covered_evidence_ids']
    assert policy['id'] in coverage['role_document_covered_evidence_ids']['gc-demo']
    assert run == before
    record_document_open(run,'fixture-source','gc-demo',ACTORS)
    migrated = document_coverage(run,ACTORS)
    assert policy['id'] in migrated['role_document_covered_evidence_ids']['gc-demo']
    assert 'second-passage' in migrated['document_covered_evidence_ids']
    next(e for e in run['evidence'] if e['id'] == 'second-passage')['text'] += ' Changed.'
    assert 'fixture-source' not in document_coverage(run,ACTORS)['document_covered_evidence_ids']


def test_unknown_evidence_never_becomes_document_coverage_or_confirmation(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = two_clauses(store)
    run['clauses'][0]['assessment']['citations'].append({'evidence_id':'missing-id','quote':'Unavailable'})
    open_required_documents(run)
    assert 'missing-id' not in document_coverage(run,ACTORS)['document_covered_evidence_ids']
    assert not detail(run,store)['document_progress']['available']
    with pytest.raises(WorkflowError,match='required documents'):
        confirm_clause(run,'new-amendment')
    run['clauses'][0]['confirmed'] = run['clauses'][1]['confirmed'] = True
    assert gate(run)


@pytest.mark.parametrize('status', ['failed','queued'])
def test_document_progress_is_unavailable_without_a_valid_ready_assessment(tmp_path, status):
    store = Store(tmp_path/'review.sqlite3')
    run = two_clauses(store)
    run['status'] = status
    if status == 'queued':
        run['clauses'] = []
    assert not detail(run,store)['document_progress']['available']


def test_api_document_reuse_preserves_actual_view_audits_and_independent_confirmations(api):
    client, app, _ = api
    run = two_clauses(
        app.state.store,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01',
    )
    app.state.store.save(run)
    policy = next(e for e in run['evidence'] if e['kind'] == 'policy')
    for evidence_id in ['fixture-source',policy['id']]:
        assert client.post(
            f'/api/runs/{run["id"]}/evidence/{evidence_id}/view',json=request_body(run),
        ).status_code == 200
    state = client.get(f'/api/runs/{run["id"]}').json()
    assert state['document_progress'] == {'opened':2,'total':2,'available':True}
    assert set(state['viewed_evidence_ids']) == {'fixture-source',policy['id']}
    assert 'second-passage' in state['document_covered_evidence_ids']
    assert not any(c['confirmed'] for c in state['clauses'])
    for clause in run['clauses']:
        assert client.post(
            f'/api/runs/{run["id"]}/clauses/{clause["amendment"]["id"]}/confirm',json=request_body(run),
        ).status_code == 200
    completion_url = f'/api/runs/{run["id"]}/complete'
    assert client.post(completion_url, json=request_body(run, action='escalate', reason=' ')).status_code == 422
    assert client.post(completion_url, json=request_body(run, action='ready_to_sign',
        reason='Proceed with signing.')).status_code == 409
    completed = client.post(completion_url,json=request_body(run,action='escalate',
        reason='The submitted exception requires General Counsel sign-off.'))
    assert completed.status_code == 200
    comments = {c['amendment']['id']: f"Review clause {c['amendment']['clause_ref']}."
                for c in run['clauses']}
    response = client.post(f'/api/runs/{run["id"]}/escalations',
                           json=request_body(run, escalation_comments=comments))
    assert response.status_code == 200
    submitted = response.json()['escalations'][-1]
    assert {c['amendment_id']: c['counsel_comment'] for c in submitted['clauses']} == comments
    assert submitted['review_decision'] == completed.json()['review_decision']
    # The assigned reviewer can decide without first opening the cited sources.
    decided = client.post(f'/api/runs/{run["id"]}/escalations/{submitted["id"]}/decisions',json={
        'actor_id':'gc-demo','amendment_id':'new-amendment','decision':'approve',
        'reason':'The submitted terms are acceptable.'})
    assert decided.status_code == 200
    assert not decided.json()['role_evidence_views'].get('gc-demo')
    # Optional evidence inspection still records the actual passage opened.
    opened = client.post(f'/api/runs/{run["id"]}/evidence/second-passage/view',
                         json=request_body(run,actor_id='gc-demo'))
    assert opened.status_code == 200
    assert opened.json()['role_evidence_views']['gc-demo'] == ['second-passage']
    # Additional actual passage clicks do not create another document-open event.
    client.post(f'/api/runs/{run["id"]}/evidence/second-passage/view',json=request_body(run))
    client.post(f'/api/runs/{run["id"]}/evidence/second-passage/view',json=request_body(run))
    events = app.state.store.events(run['id'])
    cc_events = [event for event in events if event['actor_id'] == 'counsel-demo']
    assert sum(event['action'] == 'document_opened' for event in cc_events) == 2
    assert sum(event['action'] == 'evidence_viewed' for event in cc_events) == 3
    assert len(app.state.store.get(run['id'])['viewed_evidence_ids']) == 3


@pytest.mark.parametrize('missing_from', ['citation','condition'])
def test_missing_submitted_evidence_blocks_a_decision_despite_other_opened_documents(tmp_path, missing_from):
    from backend.app.models import EscalationDecision
    from backend.app.workflow import decide_escalation, submit_escalation
    store = Store(tmp_path/'review.sqlite3')
    run = two_clauses(store,action='escalate',classification='outside_playbook',roles=['GC'],policy_ref='PB-01')
    open_required_documents(run)
    for clause in run['clauses']:
        confirm_clause(run,clause['amendment']['id'])
    run['reviewed'] = True
    submission = submit_escalation(run,'counsel-demo')
    if missing_from == 'citation':
        submission['clauses'][0]['citations'].append({'evidence_id':'unavailable','quote':'Not supplied'})
    else:
        submission['clauses'][0]['assessment']['conditions'].append({
            'description':'Missing supporting source','met':None,'evidence_ids':['unavailable'],
        })
    open_required_documents(run,'gc-demo')
    with pytest.raises(WorkflowError,match='submitted evidence is unavailable'):
        decide_escalation(run,submission['id'],EscalationDecision(
            amendment_id='new-amendment',actor_id='gc-demo',decision='approve',reason='Attempted approval.'))
    assert not submission['clauses'][0]['decisions']
