"""GC workload and classifications from synthetic stored states and explicit audit events."""
from copy import deepcopy
from datetime import date

import pytest

from backend.app.overview import CLASSIFICATIONS, MATTER_STATUSES, build_overview
from backend.app.store import Store
from backend.app.workflow import WorkflowError, submit_escalation
from tests.test_api import api
from tests.test_workflow import finish_review, ready_run

TODAY = date(2026, 11, 28)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'overview.sqlite3')


def prepared(store, *, classification='within_standard', action='accept', refs=None, roles=None):
    run = ready_run(store, action=action, classification=classification, roles=roles or [], policy_ref='PB-01')
    run['clauses'][0]['amendment'].update(clause_ref='72.4', clause_title='Synthetic clause')
    for key in ['assessment', 'original_assessment']:
        run['clauses'][0][key].update(materiality='low', policy_refs=refs or ['PB-01'], approval_roles=roles or [])
    store.save(run)
    return run


def packet(store):
    run = prepared(store, classification='outside_playbook', action='escalate',
                   refs=['PB-01','PB-06'], roles=['GC','FIN'])
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    submission['at'] = '2026-11-28T09:30:00Z'
    return run, submission


def audit(action, at, *, version=1):
    return {'action':action, 'at':at, 'version':version}


def histories(monkeypatch, store, by_run):
    monkeypatch.setattr(store, 'events', lambda run_id: by_run.get(run_id, []))


def overview(records, store, **kwargs):
    return build_overview(records, store, 'gc-demo', today=TODAY, **kwargs)


def test_empty_overview_is_zero_or_unknown_without_legacy_analytics(store):
    result = overview([], store)
    assert result['totals'] == {'matters':0,'completed_reviews':0,'waiting_decisions':0,'escalated_matters':0}
    assert result['status_counts'] == dict.fromkeys(MATTER_STATUSES, 0)
    assert result['classifications'] == CLASSIFICATIONS
    assert result['turnaround']['review'] == {'average_seconds':None,'sample_size':0,'omitted_samples':0}
    assert all(not any(value for key,value in week.items() if key != 'date') for week in result['weekly_counts'])
    assert overview([],store,period='all')['weekly_counts'] == []
    removed_fields = {
        'daily_counts', 'activity_trend', 'common_issues', 'issue_trend',
        'waiting_decisions', 'pending_decisions', 'matters',
    }
    assert not removed_fields & result.keys()


def test_current_workload_excludes_failed_and_archived_runs(store):
    processing = prepared(store)
    processing.update(status='assessing', clauses=[])
    review = prepared(store)
    started = prepared(store)
    started['review_started_version'] = started['version']
    escalated, _ = packet(store)
    returned, returned_packet = packet(store)
    returned_packet['clauses'][0]['decisions']['GC'] = {'decision':'return'}
    returned['reviewed'] = False
    completed, completed_packet = packet(store)
    completed_packet['clauses'][0]['decisions'] = {
        'GC':{'decision':'approve'}, 'FIN':{'decision':'approve'},
    }
    negotiated = prepared(store)
    finish_review(negotiated)
    negotiated['lifecycle'] = 'negotiated'
    signed = prepared(store)
    finish_review(signed)
    signed['lifecycle'] = 'signed'
    failed = prepared(store)
    failed.update(status='rate_limited', clauses=[])
    archived = prepared(store)
    finish_review(archived)
    archived['archived'] = True
    result = overview([processing,review,started,escalated,returned,completed,negotiated,signed,failed,archived],store)
    assert result['status_counts'] == {**dict.fromkeys(MATTER_STATUSES, 1), 'escalated': 2}
    assert result['totals'] == {'matters':8,'completed_reviews':4,'waiting_decisions':3,'escalated_matters':2}


@pytest.mark.parametrize('status', ['needs_configuration','rate_limited','review_required','failed'])
def test_processing_failures_are_excluded_from_current_overview(store, status):
    run = prepared(store)
    finish_review(run)
    run['status'] = status
    result = overview([run], store)
    assert result['status_counts'] == dict.fromkeys(MATTER_STATUSES, 0)
    assert not any(result['totals'].values())


def test_waiting_counts_unique_frozen_role_clause_requests_and_exact_owner_filter(store):
    run, submission = packet(store)
    submission['clauses'].append(deepcopy(submission['clauses'][0]))
    assert overview([run],store)['totals']['waiting_decisions'] == 2
    assert overview([run],store,area='GC')['totals']['waiting_decisions'] == 1
    assert overview([run],store,area='FIN')['totals']['waiting_decisions'] == 1
    submission['clauses'][0]['decisions']['GC'] = {'decision':'approve'}
    submission['clauses'][1]['decisions']['GC'] = {'decision':'approve'}
    assert overview([run],store)['totals']['waiting_decisions'] == 1
    assert overview([run],store,area='GC')['totals']['waiting_decisions'] == 0


@pytest.mark.parametrize('inactive', ['stale','old_version','archived'])
def test_current_waiting_excludes_stale_versions_and_archived_runs(store, inactive):
    run, submission = packet(store)
    if inactive == 'stale':
        submission['stale'] = True
    elif inactive == 'old_version':
        submission['version'] -= 1
    else:
        run['archived'] = True
    assert overview([run],store)['totals']['waiting_decisions'] == 0


def test_area_excludes_playbook_routes_without_a_submitted_request(store, monkeypatch):
    run, submission = packet(store)
    submission['clauses'][0]['roles'] = ['GC']
    unsubmitted = prepared(store, refs=['PB-01'])
    for item in (run, unsubmitted):
        item['clauses'][0]['assessment']['policy_refs'] = ['PB-06']
    histories(monkeypatch, store, {
        item['id']: [audit('run_created', '2026-11-28T08:00:00Z'),
                     audit('review_prepared', '2026-11-28T08:30:00Z'),
                     audit('review_completed', '2026-11-28T09:00:00Z')]
        for item in (run, unsubmitted)
    })
    overall = overview([run, unsubmitted], store)
    assert overall['totals']['matters'] == 2
    legal = overview([run, unsubmitted], store, area='GC', period='all')
    assert legal['totals'] == {'matters':1, 'completed_reviews':1, 'waiting_decisions':1, 'escalated_matters':1}
    assert legal['status_counts']['escalated'] == 1
    assert legal['status_counts']['ready_for_review'] == 0
    assert legal['turnaround']['review']['sample_size'] == 1
    assert legal['weekly_counts'][-1]['reviewed_matters'] == 1
    assert legal['classification_trend'][-1]['counts']['outside_playbook'] == 1
    for role in ('FIN', 'CR'):
        result = overview([run, unsubmitted], store, area=role, period='all')
        assert not any(result['totals'].values())
        assert not any(result['status_counts'].values())
        assert result['turnaround']['review']['sample_size'] == 0
        assert result['weekly_counts'] == result['classification_trend'] == []
    unassigned = overview([run, unsubmitted], store, area='unassigned', period='all')
    assert unassigned['totals'] == {'matters':1, 'completed_reviews':0, 'waiting_decisions':0, 'escalated_matters':0}
    assert unassigned['status_counts']['ready_for_review'] == 1
    assert unassigned['weekly_counts'][-1]['new_matters'] == 1
    assert unassigned['classification_trend'][-1]['counts']['within_standard'] == 1


def test_weeks_are_monday_utc_partial_period_only_and_matter_unique(store, monkeypatch):
    run = prepared(store)
    events = [audit('run_created','2026-11-21T12:00:00Z'),  # Outside seven-day window.
              audit('run_created','2026-11-23T00:30:00+02:00'),  # Sunday UTC.
              audit('review_completed','2026-11-23T10:00:00Z'),
              audit('review_completed','2026-11-24T10:00:00Z',version=2),
              audit('review_completed','2026-11-25T10:00:00Z',version=2)]
    histories(monkeypatch,store,{run['id']:events})
    weeks = overview([run],store,period='7')['weekly_counts']
    assert weeks == [
        {'date':'2026-11-16','new_matters':1,'reviewed_matters':0,'signed_matters':0},
        {'date':'2026-11-23','new_matters':0,'reviewed_matters':1,'signed_matters':0}]


def test_repeated_completion_for_same_version_in_a_later_week_adds_no_work(store, monkeypatch):
    run = prepared(store)
    histories(monkeypatch,store,{run['id']:[audit('review_completed','2026-11-17T10:00:00Z'),
        audit('review_completed','2026-11-24T10:00:00Z')]})
    result = overview([run],store,period='7')
    assert sum(week['reviewed_matters'] for week in result['weekly_counts']) == 0


def test_all_four_initial_classifications_count_actual_clauses_once(store, monkeypatch):
    runs = [prepared(store,classification=item['id']) for item in CLASSIFICATIONS]
    runs[2]['clauses'][0]['original_assessment']['policy_refs'] = ['PB-01','PB-09','PB-01']
    runs[2]['clauses'].append(deepcopy(runs[2]['clauses'][0]))
    histories(monkeypatch,store,{run['id']:[audit('review_prepared','2026-11-24T10:00:00Z')] for run in runs})
    result = overview(runs,store,period='7')
    assert result['classifications'] == [
        {'id':'within_standard','label':'Within standard'},
        {'id':'within_fallback','label':'Within fallback'},
        {'id':'outside_playbook','label':'Outside playbook'},
        {'id':'non_negotiable','label':'Non-negotiable'},
    ]
    assert result['classification_trend'][-1] == {
        'date':'2026-11-23', 'counts':{item['id']:1 for item in CLASSIFICATIONS}}
    assert all(not any(week['counts'].values()) for week in result['classification_trend'][:-1])


def test_first_initial_snapshot_and_date_define_classifications_not_later_changes(store, monkeypatch):
    initial = prepared(store,classification='outside_playbook',action='counter')
    initial['clauses'][0]['assessment']['classification'] = 'within_standard'
    later = prepared(store)
    later['clauses'][0]['assessment']['classification'] = 'outside_playbook'
    events = [audit('review_prepared','2026-11-17T10:00:00Z'),audit('review_prepared','2026-11-25T10:00:00Z')]
    histories(monkeypatch,store,{run['id']:events for run in [initial,later]})
    all_history = overview([initial,later],store,period='all')
    assert all_history['classification_trend'][0] == {
        'date':'2026-11-16', 'counts':{
            'within_standard':1, 'within_fallback':0, 'outside_playbook':1, 'non_negotiable':0}}
    recent = overview([initial,later],store,period='7')
    assert all(not any(week['counts'].values()) for week in recent['classification_trend'])


def test_classification_history_reports_missing_dates_or_original_snapshots(store, monkeypatch):
    no_date = prepared(store,classification='outside_playbook')
    no_snapshot = prepared(store,classification='outside_playbook')
    no_snapshot['clauses'][0].pop('original_assessment')
    histories(monkeypatch,store,{no_snapshot['id']:[audit('review_prepared','2026-11-24T10:00:00Z')]})
    result = overview([no_date,no_snapshot],store)
    assert all(not any(week['counts'].values()) for week in result['classification_trend'])
    assert result['classification_history_omitted_matters'] == 2


@pytest.mark.parametrize('classification',[None,'unknown'])
def test_unknown_initial_classification_is_omitted_without_assigning_a_bucket(store, monkeypatch, classification):
    run = prepared(store)
    run['clauses'][0]['original_assessment']['classification'] = classification
    histories(monkeypatch,store,{run['id']:[audit('review_prepared','2026-11-24T10:00:00Z')]})
    result = overview([run],store)
    assert result['classification_history_omitted_matters'] == 1
    assert all(not any(week['counts'].values()) for week in result['classification_trend'])
    assert result['classifications'] == CLASSIFICATIONS


def test_conflicting_duplicate_initial_classifications_do_not_double_count_one_clause(store, monkeypatch):
    run = prepared(store)
    duplicate = deepcopy(run['clauses'][0])
    duplicate['original_assessment']['classification'] = 'outside_playbook'
    run['clauses'].append(duplicate)
    histories(monkeypatch,store,{run['id']:[audit('review_prepared','2026-11-24T10:00:00Z')]})
    result = overview([run],store)
    assert result['classification_history_omitted_matters'] == 1
    assert all(not any(week['counts'].values()) for week in result['classification_trend'])


def test_average_uses_first_human_completion_samples_not_preparation_or_median(store, monkeypatch):
    runs = [prepared(store) for _ in range(4)]
    histories(monkeypatch,store,{
        runs[0]['id']:[audit('run_created','2026-11-20T08:00:00Z'),audit('review_completed','2026-11-22T08:00:00Z')],
        runs[1]['id']:[audit('run_created','2026-11-27T08:00:00Z'),audit('review_completed','2026-11-28T08:00:00Z')],
        runs[2]['id']:[audit('run_created','2026-11-23T08:00:00Z'),audit('review_completed','2026-11-28T08:00:00Z')],
        runs[3]['id']:[audit('run_created','2026-11-27T08:00:00Z'),audit('review_prepared','2026-11-27T09:00:00Z')]})
    result = overview(runs,store,period='7')
    # 24, 48 and 120 hours average 64 hours, while their median is 48 hours.
    assert result['turnaround']['review'] == {'average_seconds':230400.0,'sample_size':3,'omitted_samples':0}


def test_average_omits_missing_negative_and_out_of_period_samples(store, monkeypatch):
    runs = [prepared(store) for _ in range(4)]
    histories(monkeypatch,store,{
        runs[0]['id']:[audit('run_created','2026-11-28T10:00:00Z'),audit('review_completed','2026-11-28T09:00:00Z')],
        runs[1]['id']:[audit('review_completed','2026-11-28T09:00:00Z')],
        runs[2]['id']:[audit('review_completed','unknown')],
        runs[3]['id']:[audit('run_created','2026-11-20T08:00:00Z'),audit('review_completed','2026-11-21T08:00:00Z'),
                       audit('review_completed','2026-11-28T08:00:00Z',version=2)]})
    assert overview(runs,store,period='7')['turnaround']['review'] == {
        'average_seconds':None,'sample_size':0,'omitted_samples':3}


def test_archive_removes_current_work_but_preserves_signed_reviews_classifications_and_average(store, monkeypatch):
    run, submission = packet(store)
    run.update(archived=True,lifecycle='signed')
    submission['stale'] = True
    histories(monkeypatch,store,{run['id']:[audit('run_created','2026-11-28T08:00:00Z'),
        audit('review_prepared','2026-11-28T08:30:00Z'),audit('review_completed','2026-11-28T09:00:00Z'),
        audit('matter_signed','2026-11-28T12:00:00Z')]})
    result = overview([run],store,period='7')
    assert result['totals']['matters'] == result['totals']['waiting_decisions'] == 0
    assert result['weekly_counts'][-1]['signed_matters'] == result['weekly_counts'][-1]['reviewed_matters'] == 1
    assert result['turnaround']['review']['average_seconds'] == 3600
    assert result['classification_trend'][-1]['counts']['outside_playbook'] == 1


def test_historical_area_retains_preparation_for_previous_submitted_terms(store, monkeypatch):
    run, previous = packet(store)
    previous['stale'] = True
    previous['clauses'][0]['roles'] = ['HoP']
    current = {**deepcopy(previous), 'id': 'current', 'stale': False}
    current['clauses'][0]['roles'] = ['GC']
    run['escalations'].append(current)
    histories(monkeypatch,store,{run['id']:[
        audit('run_created','2026-11-28T08:00:00Z'),
        audit('review_prepared','2026-11-28T08:30:00Z'),
        audit('review_completed','2026-11-28T09:00:00Z'),
    ]})
    legal, privacy = overview([run],store,area='GC'), overview([run],store,area='HoP')
    assert legal['totals']['matters'] == 1 and privacy['totals']['matters'] == 0
    assert legal['totals']['waiting_decisions'] == 1 and privacy['totals']['waiting_decisions'] == 0
    assert legal['turnaround']['review']['sample_size'] == 1
    assert privacy['turnaround']['review']['sample_size'] == 1
    assert privacy['classification_trend'][-1]['counts']['outside_playbook'] == 1


@pytest.mark.parametrize('actor_id', ['counsel-demo','fin-demo','unknown-person'])
def test_overview_rejects_non_gc_and_unknown_identities(store, actor_id):
    with pytest.raises(WorkflowError):
        build_overview([],store,actor_id)


def test_http_contract_role_options_and_invalid_filters(api):
    client, app, _ = api
    prepared(app.state.store)
    for actor_id in ['counsel-demo','fin-demo','unknown-person']:
        assert client.get('/api/overview',params={'actor_id':actor_id}).status_code == 409
    response = client.get('/api/overview',params={'actor_id':'gc-demo','area':'GC','period':'7'})
    assert response.status_code == 200
    data = response.json()
    assert data.keys() == {'totals','status_counts','decision_counts','filters','weekly_counts','classifications',
                           'classification_trend','turnaround','classification_history_omitted_matters'}
    assert data['filters']['areas'] == [
        {'value':'all','label':'All areas'}, {'value':'unassigned','label':'Not assigned'},
        {'value':'HCL','label':'Head of Commercial Legal'},
        {'value':'GC','label':'General Counsel'}, {'value':'CR','label':'Credit Risk'},
        {'value':'FIN','label':'Finance (Pricing)'}, {'value':'HoP','label':'Head of Privacy'},
        {'value':'HIS','label':'Head of Information Security'}]
    assert client.get('/api/overview', params={'area':'unassigned'}).status_code == 200
    for params in [{'area':'corporate'},{'period':'365'}]:
        assert client.get('/api/overview',params=params).status_code == 422


def test_escalation_bar_counts_current_role_decisions_not_classifications(store):
    pending, _ = packet(store)
    accepted, accepted_packet = packet(store)
    accepted_packet['clauses'][0]['decisions'] = {
        'GC': {'decision': 'approve'}, 'FIN': {'decision': 'decline'},
    }
    returned, returned_packet = packet(store)
    returned_packet['clauses'][0]['decisions'] = {
        'GC': {'decision': 'return'}, 'FIN': {'decision': 'approve'},
    }
    # Duplicate frozen rows do not inflate the same owner request.
    accepted_packet['clauses'].append(deepcopy(accepted_packet['clauses'][0]))
    records = [pending, accepted, returned]
    counts = overview(records, store)['decision_counts']
    assert counts == {'needs_review': 2, 'accepted': 2, 'declined': 1, 'returned': 1}
    assert overview(records, store, area='GC')['decision_counts'] == {
        'needs_review': 1, 'accepted': 1, 'declined': 0, 'returned': 1,
    }
    assert overview(records, store, area='FIN')['decision_counts'] == {
        'needs_review': 1, 'accepted': 1, 'declined': 1, 'returned': 0,
    }
    assert overview(records, store, period='7')['decision_counts'] == counts
    assert overview(records, store)['totals']['waiting_decisions'] == counts['needs_review']


@pytest.mark.parametrize('inactive', ['stale', 'old_version', 'archived'])
def test_escalation_bar_omits_inactive_packets_and_retains_zero_categories(store, inactive):
    run, submission = packet(store)
    submission['clauses'][0]['decisions']['GC'] = {'decision': 'approve'}
    if inactive == 'stale':
        submission['stale'] = True
    elif inactive == 'old_version':
        submission['version'] -= 1
    else:
        run['archived'] = True
    assert overview([run], store)['decision_counts'] == {
        'needs_review': 0, 'accepted': 0, 'declined': 0, 'returned': 0,
    }


def test_reassessment_does_not_backdate_current_original_into_ambiguous_legacy_history(store, monkeypatch):
    import json
    run = prepared(store,classification='outside_playbook')
    old_clauses = deepcopy(run['clauses'])
    run['version'] = 2
    for key in ['assessment','original_assessment']:
        run['clauses'][0][key]['classification'] = 'within_standard'
    events = [
        audit('review_prepared','2026-11-17T10:00:00Z',version=1),
        {**audit('assessment_invalidated','2026-11-25T10:00:00Z',version=1),
         'detail':json.dumps({'clauses':old_clauses,'reason':'Recovered supporting evidence.'})},
        audit('review_prepared','2026-11-25T10:01:00Z',version=2),
    ]
    histories(monkeypatch,store,{run['id']:events})
    result = overview([run],store,period='all')
    assert result['classification_history_omitted_matters'] == 1
    assert all(not any(week['counts'].values()) for week in result['classification_trend'])


def test_recorded_initial_snapshot_counts_the_classification_for_actual_recipient(store, monkeypatch):
    import json
    from backend.app.overview import classification_snapshot
    run, submission = packet(store)
    submission['clauses'][0]['roles'] = ['GC']
    first_snapshot = classification_snapshot(run)
    run['version'] = 2
    submission['version'] = run['version']
    for key in ['assessment','original_assessment']:
        run['clauses'][0][key].update(classification='within_standard',policy_refs=['PB-09'])
    second_snapshot = classification_snapshot(run)
    assert first_snapshot[0]['classification'] == 'outside_playbook'
    events = [
        {**audit('review_prepared','2026-11-17T10:00:00Z',version=1),
         'detail':json.dumps({'classification_snapshot':first_snapshot})},
        audit('assessment_invalidated','2026-11-25T10:00:00Z',version=1),
        {**audit('review_prepared','2026-11-25T10:01:00Z',version=2),
         'detail':json.dumps({'classification_snapshot':second_snapshot})},
    ]
    histories(monkeypatch,store,{run['id']:events})
    original_owner = overview([run],store,period='all',area='GC')
    new_owner = overview([run],store,period='all',area='HoP')
    assert original_owner['classification_trend'][0]['date'] == '2026-11-16'
    assert sum(week['counts']['outside_playbook'] for week in original_owner['classification_trend']) == 1
    assert sum(week['counts']['within_standard'] for week in original_owner['classification_trend']) == 0
    assert not new_owner['classification_trend']
    assert original_owner['classification_history_omitted_matters'] == 0
    assert new_owner['totals']['matters'] == 0 and original_owner['totals']['matters'] == 1
    recent = overview([run],store,period='7')
    assert all(not any(week['counts'].values()) for week in recent['classification_trend'])


def test_later_recorded_snapshot_cannot_replace_an_unknown_legacy_first_review(store, monkeypatch):
    import json
    from backend.app.overview import classification_snapshot
    run = prepared(store,classification='within_fallback')
    events = [
        audit('review_prepared','2026-11-17T10:00:00Z',version=1),
        {**audit('review_prepared','2026-11-25T10:00:00Z',version=2),
         'detail':json.dumps({'classification_snapshot':classification_snapshot(run)})},
    ]
    histories(monkeypatch,store,{run['id']:events})
    result = overview([run],store,period='all')
    assert result['classification_history_omitted_matters'] == 1
    assert all(not any(week['counts'].values()) for week in result['classification_trend'])


def test_legacy_first_snapshot_still_counts_a_superseded_submission(store, monkeypatch):
    import json
    from backend.app.overview import classification_snapshot
    run, submission = packet(store)
    submission['stale'] = True
    first = classification_snapshot(run)
    first[0]['roles'] = ['FIN']
    run['version'] = 2
    for key in ['assessment','original_assessment']:
        run['clauses'][0][key].update(classification='within_standard',policy_refs=['PB-09'])
    second = classification_snapshot(run)
    assert first[0]['classification'] == 'outside_playbook'
    events = [
        {**audit('review_prepared','2026-11-17T10:00:00Z',version=1),
         'detail':json.dumps({'message':'Initial review prepared.','classification_snapshot':first})},
        audit('assessment_invalidated','2026-11-25T10:00:00Z',version=1),
        {**audit('review_prepared','2026-11-25T10:01:00Z',version=2),
         'detail':json.dumps({'message':'Reassessment prepared.','classification_snapshot':second})},
    ]
    histories(monkeypatch,store,{run['id']:events})
    result = overview([run],store,period='all',area='GC')
    assert result['totals']['matters'] == 0
    assert result['classification_history_omitted_matters'] == 0
    assert result['classification_trend'][0]['counts']['outside_playbook'] == 1
    assert sum(row['counts']['within_standard'] for row in result['classification_trend']) == 0
    assert not any(any(row['counts'].values()) for row in overview([run],store,area='HoP')['classification_trend'])


def test_later_snapshot_cannot_replace_an_ambiguous_legacy_first_review(store, monkeypatch):
    import json
    from backend.app.overview import classification_snapshot
    run = prepared(store)
    run['version'] = 2
    events = [
        audit('review_prepared','2026-11-17T10:00:00Z',version=1),
        {**audit('review_prepared','2026-11-25T10:00:00Z',version=2),
         'detail':json.dumps({'classification_snapshot':classification_snapshot(run)})},
    ]
    histories(monkeypatch,store,{run['id']:events})
    result = overview([run],store,period='all')
    assert result['classification_history_omitted_matters'] == 1
    assert not any(any(row['counts'].values()) for row in result['classification_trend'])
