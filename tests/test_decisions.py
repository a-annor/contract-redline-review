"""Personal decision rows and counts share frozen request grain; no inference."""
from copy import deepcopy

import pytest

from backend.app.decisions import build_decisions
from backend.app.models import ClauseUpdate, EscalationDecision
from backend.app.store import Store
from backend.app.workflow import WorkflowError, decide_escalation, override_clause, submit_escalation
from tests.test_api import api
from tests.test_workflow import finish_review, open_submission_evidence, ready_run


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'decisions.sqlite3')


def request_run(store, roles=None):
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=roles or ['GC'], policy_ref='PB-01')
    run['matter']['deal']['target_signature_date'] = '2026-12-04'
    run['clauses'][0]['amendment']['clause_title'] = 'Synthetic proposed exception'
    finish_review(run)
    packet = submit_escalation(run, 'counsel-demo')
    store.event(run, 'counsel-demo', 'escalation_submitted', packet['id'])
    store.save(run)
    return run, packet


def record(packet, decision='approve', actor_id='gc-demo', role='GC', at='2026-11-28T12:00:00Z'):
    packet['clauses'][0]['decisions'][role] = {
        'actor_id':actor_id, 'decision':decision, 'at':at, 'reason':'Synthetic recorded reason.',
    }


def test_empty_data_has_zero_counts_at_the_same_grain_as_rows(store):
    result = build_decisions([],store,'gc-demo')
    assert result == {'counts':{'needs_review':0,'accepted':0,'declined':0,'returned':0},'decisions':[]}


def test_joint_request_and_duplicate_snapshot_only_add_selected_owner_once(store):
    run, packet = request_run(store, roles=['GC','FIN'])
    packet['clauses'].append(deepcopy(packet['clauses'][0]))
    result = build_decisions([run],store,'gc-demo')
    assert result['counts']['needs_review'] == len(result['decisions']) == 1
    row = result['decisions'][0]
    assert row['submission_id'] == packet['id']
    assert row['current'] and row['version'] == 1 and row['decided_at'] is None
    assert row['clause_title'] == 'Synthetic proposed exception' and row['target_signature'] == '2026-12-04'
    assert row['requested_at'] and row['status'] == 'needs_review'
    finance = build_decisions([run],store,'fin-demo')
    assert finance['counts']['needs_review'] == 1
    assert finance['decisions'][0]['id'] != row['id']


@pytest.mark.parametrize('outcome,status', [('approve','accepted'),('decline','declined'),('return','returned')])
def test_recorded_outcome_mapping_counts_rows_and_preserves_actor_reason(store, outcome, status):
    run, packet = request_run(store)
    record(packet, outcome)
    result = build_decisions([run],store,'gc-demo')
    assert result['counts'][status] == 1 and sum(result['counts'].values()) == len(result['decisions']) == 1
    row = result['decisions'][0]
    assert row['status'] == status and row['reason'] == 'Synthetic recorded reason.'
    assert row['decided_at'] == '2026-11-28T12:00:00+00:00' and row['current']


@pytest.mark.parametrize('change', [
    'stale','version','archived','self_submitted','other_clause','other_role','not_escalate',
])
def test_pending_rows_require_current_relevant_actionable_requests(store, change):
    run, packet = request_run(store)
    if change == 'stale':
        packet['stale'] = True
    elif change == 'version':
        run['version'] += 1
    elif change == 'archived':
        run['archived'] = True
    elif change == 'self_submitted':
        packet['submitted_by'] = 'gc-demo'
    elif change == 'other_clause':
        packet['clauses'][0]['amendment_id'] = 'another-clause'
    elif change == 'other_role':
        run['clauses'][0]['assessment']['approval_roles'] = ['FIN']
    else:
        run['clauses'][0]['assessment']['recommendation'] = 'counter'
    result = build_decisions([run],store,'gc-demo')
    assert not result['decisions'] and sum(result['counts'].values()) == 0


def test_no_submission_is_not_a_personal_decision_request(store):
    run, _ = request_run(store)
    run['escalations'] = []
    assert not build_decisions([run],store,'gc-demo')['decisions']


def test_completed_decisions_are_isolated_by_actor_and_role(store):
    other_actor, packet = request_run(store)
    record(packet,actor_id='another-gc')
    other_role, finance_packet = request_run(store,roles=['FIN'])
    record(finance_packet,actor_id='fin-demo',role='FIN')
    assert not build_decisions([other_actor,other_role],store,'gc-demo')['decisions']
    assert build_decisions([other_actor,other_role],store,'fin-demo')['counts']['accepted'] == 1


@pytest.mark.parametrize('change', ['stale','version','archived','removed_clause'])
def test_recorded_personal_history_is_retained_after_supersession_or_archive(store, change):
    run, packet = request_run(store)
    record(packet,'return')
    if change == 'stale':
        packet['stale'] = True
    elif change == 'version':
        run['version'] += 1
    elif change == 'archived':
        run['archived'] = True
    else:
        run['clauses'] = []
    result = build_decisions([run],store,'gc-demo')
    assert result['counts']['returned'] == 1 and not result['decisions'][0]['current']


def test_requested_dates_use_matching_audit_events_not_packet_dates_and_sort_pending_first(store, monkeypatch):
    oldest, old_packet = request_run(store)
    newest, new_packet = request_run(store)
    unknown, _ = request_run(store)
    completed_old, old_done = request_run(store)
    completed_new, new_done = request_run(store)
    completed_unknown, missing_done = request_run(store)
    record(old_done,at='2026-11-25T10:00:00Z')
    record(new_done,at='2026-11-28T10:00:00Z')
    record(missing_done,at='invalid')
    histories = {
        oldest['id']:[{'action':'escalation_submitted','at':'2026-11-01T12:30:00+02:00','detail':old_packet['id']},
                       {'action':'escalation_submitted','at':'2026-11-02T12:00:00Z','detail':old_packet['id']}],
        newest['id']:[{'action':'escalation_submitted','at':'2026-11-27T12:00:00Z','detail':new_packet['id']}],
        unknown['id']:[{'action':'escalation_submitted','at':'2026-11-01T12:00:00Z','detail':'unrelated-packet'}],
    }
    monkeypatch.setattr(store,'events',lambda run_id:histories.get(run_id,[]))
    result = build_decisions([unknown,newest,completed_old,oldest,completed_unknown,completed_new],store,'gc-demo')
    rows = result['decisions']
    assert [row['run_id'] for row in rows] == [
        oldest['id'],newest['id'],unknown['id'],completed_new['id'],completed_old['id'],completed_unknown['id']]
    assert rows[0]['requested_at'] == '2026-11-01T10:30:00+00:00'
    assert rows[2]['requested_at'] is None and rows[-1]['decided_at'] is None
    assert rows[-1]['status'] == 'accepted'  # Missing date does not invent or erase a recorded outcome.


def test_return_and_refreeze_create_a_new_request_without_erasing_own_return_record(store):
    run, original = request_run(store)
    open_submission_evidence(run,'gc-demo')
    decide_escalation(run,original['id'],EscalationDecision(
        amendment_id='new-amendment',actor_id='gc-demo',decision='decline',reason='Revise these exact terms.'))
    original['clauses'][0]['decisions']['GC']['decision'] = 'return'
    override_clause(run,'new-amendment',ClauseUpdate(
        expected_version=1,recommendation='escalate',approval_roles=['GC'],
        rationale='Revised position for another decision.',counter_language='Narrower proposed wording.'))
    run['summary'].update(text='Revised terms require a new decision.',stale=False,edited=True)
    finish_review(run)
    renewed = submit_escalation(run,'counsel-demo')
    store.event(run,'counsel-demo','escalation_submitted',renewed['id'])
    result = build_decisions([run],store,'gc-demo')
    assert result['counts'] == {'needs_review':1,'accepted':0,'declined':0,'returned':1}
    assert result['decisions'][0]['status'] == 'needs_review' and result['decisions'][0]['current']
    assert result['decisions'][0]['version'] == 2
    assert result['decisions'][1]['status'] == 'returned' and not result['decisions'][1]['current']
    assert result['decisions'][0]['id'] != result['decisions'][1]['id']


@pytest.mark.parametrize('actor_id', ['counsel-demo','unknown-person'])
def test_unknown_or_reviewing_identity_cannot_open_personal_specialist_decisions(store, actor_id):
    with pytest.raises(WorkflowError):
        build_decisions([],store,actor_id)


def test_http_contract_counts_exact_rows_and_never_submits_processing_work(api, monkeypatch):
    client, app, _ = api
    run, _ = request_run(app.state.store)
    app.state.store.save(run)
    def forbidden(*args,**kwargs):
        raise AssertionError('The read-only decisions endpoint must not submit inference work.')
    monkeypatch.setattr(app.state.worker,'submit',forbidden)
    for actor_id in ['counsel-demo','unknown-person']:
        assert client.get('/api/decisions',params={'actor_id':actor_id}).status_code == 409
    response = client.get('/api/decisions',params={'actor_id':'gc-demo'})
    assert response.status_code == 200
    body = response.json()
    assert body.keys() == {'counts','decisions'}
    assert sum(body['counts'].values()) == len(body['decisions']) == 1
    assert body['decisions'][0].keys() == {
        'id','submission_id','run_id','merchant_name','clause_ref','clause_title','status','requested_at',
        'decided_at','version','current','reason','target_signature'}
