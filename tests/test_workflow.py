"""State and server-side workflow regressions, using labelled synthetic fixtures."""
from copy import deepcopy
from pathlib import Path

import pytest

from backend.app.models import Amendment, Citation, ClauseAssessment, ClauseUpdate, EscalationDecision
from backend.app.policy import reference_evidence
from backend.app.store import Store
from backend.app.workflow import (
    WorkflowError, check_version, confirm_clause, decide_escalation, detail,
    gate, next_step, override_clause, required_evidence, submit_escalation,
)

ROOT = Path(__file__).resolve().parents[1]


def make_run(store: Store) -> dict:
    return store.create_run(
        'Synthetic review',
        {'matter_id': 'NEW-TEST', 'merchant': {'legal_name': 'Independent Test Merchant'},
         'deal': {}, 'redlines': [], 'documents': []},
        current_date='2027-01-15',
    )


def test_action_history_survives_state_save_and_restart(tmp_path: Path):
    path = tmp_path / 'reviews.sqlite3'
    store = Store(path)
    run = make_run(store)
    store.event(run, 'counsel-demo', 'override', 'Changed recommendation with a reason')
    original_events = store.events(run['id'])

    # A mutable response/state document must not be able to replace prior events.
    run['events'] = []
    run['summary']['text'] = 'Updated summary'
    store.save(run)
    reopened = Store(path)
    assert reopened.events(run['id']) == original_events
    assert [event['action'] for event in original_events] == ['run_created', 'override']
    assert 'events' not in reopened.get(run['id'])
    assert reopened.get(run['id'])['summary']['text'] == 'Updated summary'


def test_restart_exposes_interrupted_run_instead_of_permanent_spinner(tmp_path: Path):
    path = tmp_path / 'reviews.sqlite3'
    store = Store(path)
    run = make_run(store)
    run.update(status='assessing', stage='Assessing changes')
    store.save(run)
    reopened = Store(path)
    reopened.recover_interrupted()
    restored = reopened.get(run['id'])
    assert restored['status'] == 'failed'
    assert restored['stage'] == 'Interrupted'
    assert 'Retry' in restored['error']
    assert reopened.events(run['id'])[-1]['action'] == 'run_interrupted'


def test_each_run_retains_its_explicit_current_date(tmp_path: Path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = make_run(store)
    assert store.get(run['id'])['current_date'] == '2027-01-15'




# These fixtures exercise controls, not legal-reasoning accuracy.
def ready_run(store, *, action='accept', classification='within_standard', roles=None,
              policy_ref='G1', fallback_id=None, hard_line=False):
    run = make_run(store)
    run['matter']['merchant']['risk_tier'] = 1
    run['matter']['deal'].update(estimated_annual_volume_eur=1_000_000_000, order_form_status='Not yet issued')
    policy = [e.model_dump() for e in reference_evidence(ROOT / 'playbook.md', 'policy')]
    selected = next(e for e in policy if policy_ref in e['text'])
    source = {'id': 'fixture-source', 'source_id': 'new-source', 'source_name': 'New contract',
              'locator': 'clause 99.1', 'text': 'Original wording. Proposed wording.',
              'kind': 'docx', 'source_hash': 'fixture-hash'}
    amendment = Amendment(id='new-amendment', clause_ref='99.1', original_text='Original wording.',
                          proposed_text='Proposed wording.', evidence_ids=[source['id']]).model_dump()
    assessment = ClauseAssessment(amendment_id=amendment['id'], actual_change='Synthetic control fixture',
        materiality='high', classification=classification, recommendation=action,
        recommendation_reason={
            'text': 'The proposed wording fits the fixture policy.',
            'citations': [{'evidence_id': source['id'], 'quote': 'Proposed wording.'}],
        } if action else None,
        rationale='Synthetic fixture; not a legal assessment.', policy_refs=[policy_ref],
        citations=[Citation(evidence_id=source['id'], quote='Proposed wording.'),
                   Citation(evidence_id=selected['id'], quote=selected['text'].splitlines()[0])],
        rationale_citations=[Citation(evidence_id=source['id'], quote='Proposed wording.'),
                             Citation(evidence_id=selected['id'], quote=selected['text'].splitlines()[0])],
        approval_roles=roles or [], fallback_id=fallback_id, hard_line=hard_line).model_dump()
    run.update(status='ready', stage='Ready for review', evidence=policy+[source], amendments=[amendment],
               clauses=[{'amendment':amendment, 'assessment':assessment,
                         'original_assessment':deepcopy(assessment), 'confirmed':False, 'version':1}])
    run['summary'] = {'text':'Synthetic summary. Review these terms. Resolve the outstanding actions.',
                      'evidence_ids':[source['id']], 'edited':False, 'stale':False}
    return run


def finish_review(run):
    run['viewed_evidence_ids'] = required_evidence(run['clauses'][0])
    confirm_clause(run, 'new-amendment')
    run['reviewed'] = True


def open_submission_evidence(run, actor_id):
    run.setdefault('role_evidence_views', {})[actor_id] = [
        c['evidence_id'] for c in run['clauses'][0]['assessment']['citations']]


def test_opening_evidence_alone_does_not_complete_review(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    with pytest.raises(WorkflowError, match='Open all required documents'):
        confirm_clause(run, 'new-amendment')
    run['viewed_evidence_ids'] = required_evidence(run['clauses'][0])
    assert gate(run)  # Explicit clause confirmation is still required.
    confirm_clause(run, 'new-amendment')
    assert not gate(run)
    assert not detail(run, store)['review_complete']  # Completion is a separate action.
    run['reviewed'] = True
    assert detail(run, store)['review_complete']


def test_shared_citations_are_deduplicated_in_progress(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    other = deepcopy(run['clauses'][0])
    other['amendment']['id'] = 'another-amendment'
    other['assessment']['amendment_id'] = 'another-amendment'
    other['amendment']['clause_ref'] = '100.1'
    run['clauses'].append(other)
    required = required_evidence(run['clauses'][0])
    run['viewed_evidence_ids'] = required
    progress = detail(run, store)['progress']
    assert progress['required'] == len(required)
    assert progress['viewed'] == len(required)
    assert progress['total'] == 2


def test_disposition_does_not_turn_unknown_evidence_into_clearance(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'))
    run['issues'] = [{'id':'missing', 'source_id':'absent', 'message':'Unavailable material evidence',
                      'blocking':True, 'disposition':None, 'owner':None}]
    finish_review(run)
    assert gate(run)
    run['issues'][0].update(disposition='Ask the merchant for a readable copy.',owner='Commercial Counsel')
    assert not gate(run)
    assert next_step(run) is None


def test_undetermined_assessment_does_not_become_ready_to_sign(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'))
    run['clauses'][0]['assessment'].update(classification=None,recommendation=None,
                                         uncertainty=['Need a signed source to establish applicability.'])
    assert next_step(run) is None


def test_conditional_approvals_stay_out_of_escalation_queue(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='counter', classification='outside_playbook', policy_ref='PB-01')
    assessment = run['clauses'][0]['assessment']
    assessment['policy_refs'].append('G5')
    state = detail(run, store)
    assert state['clauses'][0]['conditional_approval_roles'] == ['GC']
    assert state['required_roles'] == []
    assert state['next_step'] == 'negotiate'

    assessment['policy_refs'].append('G9')
    assert detail(run, store)['clauses'][0]['conditional_approval_roles'] == []


def test_override_preserves_proposal_and_invalidates_review(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    finish_review(run)
    original = deepcopy(run['clauses'][0]['original_assessment'])
    old,new = override_clause(run,'new-amendment',ClauseUpdate(expected_version=1,
        recommendation='counter',rationale='Use the standard wording.'))
    assert old['recommendation'] == 'accept'
    assert new['recommendation'] == 'counter'
    assert new['counter_language'] is None
    assert new['rationale_citations'] == []
    assert original['rationale_citations']
    assert new['recommendation_reason'] is None
    assert original['recommendation_reason']
    assert run['clauses'][0]['original_assessment'] == original
    assert run['clauses'][0]['counsel_comment'] == 'Use the standard wording.'
    assert not run['reviewed']
    assert not run['clauses'][0]['confirmed']
    assert run['summary']['stale']
    state = detail(run, store)
    assert state['next_step'] == 'negotiate'
    assert state['ai_recommendation']['action'] == 'ready_to_sign'
    assert 'All proposed changes are acceptable' in state['ai_recommendation']['reason']
    with pytest.raises(WorkflowError,match='changed'):
        check_version(run,1)


def test_stale_summary_blocks_completion(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    finish_review(run)
    run['summary']['stale'] = True
    assert gate(run)
    assert not detail(run,store)['review_complete']


def test_specialist_fallback_cannot_be_self_approved_by_override(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='escalate',classification='within_fallback',
                    roles=['CR','FIN'],policy_ref='PB-06',fallback_id='PB-06-B')
    with pytest.raises(WorkflowError):
        override_clause(run,'new-amendment',ClauseUpdate(expected_version=1,
            recommendation='accept',rationale='Counsel thinks this is fine.'))


def test_override_cannot_change_to_a_wrong_but_existing_escalation_role(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='escalate',classification='outside_playbook',
                    roles=['GC'],policy_ref='PB-01')
    with pytest.raises(WorkflowError):
        override_clause(run,'new-amendment',ClauseUpdate(expected_version=1,
            recommendation='escalate',rationale='Use a different team.',approval_roles=['HIS']))


@pytest.mark.parametrize(('policy_ref', 'roles'), [('PB-01', ['GC']), ('PB-06', ['CR', 'FIN'])])
def test_override_to_escalate_uses_the_cited_route(tmp_path, policy_ref, roles):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'), action='counter',
                    classification='outside_playbook', policy_ref=policy_ref)
    run['clauses'][0]['assessment']['counter_language'] = 'An alternative for negotiation.'
    _, new = override_clause(run, 'new-amendment', ClauseUpdate(expected_version=1,
        recommendation='escalate', rationale='The merchant insists on its proposed wording.'))
    assert new['approval_roles'] == roles
    assert new['counter_language'] is None


def test_identified_hard_line_cannot_be_waived_through_override(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='counter',classification='non_negotiable',hard_line=True)
    for action in ['accept','escalate']:
        with pytest.raises(WorkflowError,match='non-negotiable'):
            override_clause(run,'new-amendment',ClauseUpdate(expected_version=1,
                recommendation=action,rationale='Please waive this.',approval_roles=['GC']))


def test_joint_escalation_requires_each_named_role_without_document_openings(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='escalate',classification='within_fallback',
                    roles=['CR','FIN'],policy_ref='PB-06',fallback_id='PB-06-B')
    with pytest.raises(WorkflowError,match='Complete'):
        submit_escalation(run,'counsel-demo')
    finish_review(run)
    submission = submit_escalation(run,'counsel-demo')
    assert next_step(run) == 'escalate'
    req = EscalationDecision(amendment_id='new-amendment',actor_id='cr-demo',decision='approve',reason='Approved these exact terms.')
    decide_escalation(run,submission['id'],req)
    assert next_step(run) == 'escalate'
    req.actor_id='fin-demo'
    decide_escalation(run,submission['id'],req)
    assert next_step(run) == 'ready_to_sign'
    assert run['summary']['stale']


def test_wrong_role_and_self_approval_are_blocked(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='escalate',classification='outside_playbook',
                    roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run,'counsel-demo')
    with pytest.raises(WorkflowError,match='own escalation'):
        decide_escalation(run,submission['id'],EscalationDecision(amendment_id='new-amendment',
            actor_id='counsel-demo',decision='approve',reason='Self approve.'))
    with pytest.raises(WorkflowError,match='not authorised'):
        decide_escalation(run,submission['id'],EscalationDecision(amendment_id='new-amendment',
            actor_id='security-demo',decision='approve',reason='Wrong role.'))


def test_escalation_submits_merchant_terms_instead_of_suggested_fallback(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'), action='escalate',
                    classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    run['clauses'][0]['assessment']['counter_language'] = 'Alternative fallback wording.'
    finish_review(run)

    submission = submit_escalation(run, 'counsel-demo')

    assert submission['clauses'][0]['terms'] == run['clauses'][0]['amendment']['proposed_text']
    assert submission['clauses'][0]['assessment']['counter_language'] == 'Alternative fallback wording.'


def test_reviewer_cannot_approve_a_packet_with_different_terms(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'), action='escalate',
                    classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    submission['clauses'][0]['terms'] = 'Different wording.'

    with pytest.raises(WorkflowError, match='review and resubmit'):
        decide_escalation(run, submission['id'], EscalationDecision(
            amendment_id='new-amendment', actor_id='gc-demo', decision='approve',
            reason='Approve the exception.',
        ))

    assert submission['clauses'][0]['decisions'] == {}


def test_declined_terms_require_a_revised_position(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store,action='escalate',classification='outside_playbook',
                    roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run,'counsel-demo')
    open_submission_evidence(run,'gc-demo')
    decide_escalation(run,submission['id'],EscalationDecision(amendment_id='new-amendment',
        actor_id='gc-demo',decision='decline',reason='Change these terms before proceeding.'))
    assert next_step(run) == 'negotiate'
    assert gate(run)
    assert not run['reviewed']
    assert detail(run, store)['matter_status'] == 'in_progress'


def test_changed_terms_cannot_use_old_escalation_signoff(tmp_path):
    run = ready_run(Store(tmp_path / 'reviews.sqlite3'),action='escalate',classification='outside_playbook',
                    roles=['GC'],policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run,'counsel-demo')
    override_clause(run,'new-amendment',ClauseUpdate(expected_version=1,recommendation='counter',
        rationale='Return to standard terms.',counter_language='Original wording.'))
    assert submission['stale']
    with pytest.raises(WorkflowError,match='stale'):
        decide_escalation(run,submission['id'],EscalationDecision(amendment_id='new-amendment',
            actor_id='gc-demo',decision='approve',reason='Old terms approved.'))


def test_escalated_flag_means_a_current_submission_awaits_a_role_decision(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='within_fallback',
                    roles=['CR', 'FIN'], policy_ref='PB-06', fallback_id='PB-06-B')
    assert not detail(run, store)['escalated']  # A recommendation is not a submission.
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    assert detail(run, store)['escalated']
    pending = deepcopy(submission)
    for actor_id in ['cr-demo', 'fin-demo']:
        open_submission_evidence(run, actor_id)
        decide_escalation(run, submission['id'], EscalationDecision(
            amendment_id='new-amendment', actor_id=actor_id, decision='approve',
            reason='Synthetic sign-off against submitted terms.'))
        assert detail(run, store)['escalated'] == (actor_id == 'cr-demo')
    run['escalations'] = [pending]
    pending['stale'] = True
    assert not detail(run, store)['escalated']
    pending['stale'] = False
    run['version'] += 1
    assert not detail(run, store)['escalated']  # An old version cannot flag current work.


def test_lifecycle_requires_review_clearance_and_negotiated_before_signed(tmp_path):
    from backend.app.workflow import record_lifecycle
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    assert detail(run, store)['matter_status'] == 'ready_for_review'
    with pytest.raises(WorkflowError, match='Complete review'):
        record_lifecycle(run, 'negotiated', 'counsel-demo')
    finish_review(run)
    with pytest.raises(WorkflowError, match='negotiated before'):
        record_lifecycle(run, 'signed', 'counsel-demo')
    record_lifecycle(run, 'negotiated', 'counsel-demo')
    assert detail(run, store)['matter_status'] == 'negotiated'
    assert run['version'] == 1
    record_lifecycle(run, 'signed', 'counsel-demo')
    assert detail(run, store)['matter_status'] == 'signed'
    assert run['version'] == 1 and not detail(run, store)['can_complete']
    with pytest.raises(WorkflowError, match='read-only'):
        override_clause(run, 'new-amendment', ClauseUpdate(expected_version=1,
            recommendation='counter', rationale='Changed terms.', counter_language='Original wording.'))


@pytest.mark.parametrize('blocker', ['summary', 'uncertainty', 'counter', 'pending_signoff'])
def test_lifecycle_cannot_bypass_outstanding_blockers(tmp_path, blocker):
    from backend.app.workflow import record_lifecycle
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    finish_review(run)
    if blocker == 'summary':
        run['summary']['stale'] = True
    elif blocker == 'uncertainty':
        run['clauses'][0]['assessment']['uncertainty'] = ['Missing material fact.']
    elif blocker == 'counter':
        run['clauses'][0]['assessment']['recommendation'] = 'counter'
    else:
        run['clauses'][0]['assessment'].update(recommendation='escalate', approval_roles=['GC'])
    with pytest.raises(WorkflowError, match='Complete review'):
        record_lifecycle(run, 'negotiated', 'counsel-demo')
    assert detail(run, store)['matter_status'] == 'in_progress'


def test_new_terms_reset_negotiated_status(tmp_path):
    from backend.app.workflow import record_lifecycle
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store)
    finish_review(run)
    record_lifecycle(run, 'negotiated', 'counsel-demo')
    override_clause(run, 'new-amendment', ClauseUpdate(expected_version=1,
        recommendation='counter', rationale='Return to the original position.', counter_language='Original wording.'))
    assert run['lifecycle'] == 'in_progress'
    assert not run['reviewed'] and run['version'] == 2


def test_one_matter_status_tracks_preparation_review_and_failures(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = make_run(store)
    assert detail(run, store)['matter_status'] == 'processing'
    run = ready_run(store)
    assert detail(run, store)['matter_status'] == 'ready_for_review'
    run['status'] = 'failed'
    assert detail(run, store)['matter_status'] == 'failed'
    run['status'] = 'ready'
    assert detail(run, store)['matter_status'] == 'ready_for_review'
    finish_review(run)
    # Counsel review alone does not establish agreed terms or signature.
    assert detail(run, store)['matter_status'] == 'in_progress'


def returned_review(store, *, joint=False):
    run = ready_run(
        store, action='escalate', classification='within_fallback' if joint else 'outside_playbook',
        roles=['CR','FIN'] if joint else ['GC'], policy_ref='PB-06' if joint else 'PB-01',
        fallback_id='PB-06-B' if joint else None,
    )
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    decision_owner = 'cr-demo' if joint else 'gc-demo'
    open_submission_evidence(run, decision_owner)
    decide_escalation(run, submission['id'], EscalationDecision(
        amendment_id='new-amendment', actor_id=decision_owner, decision='decline',
        reason='Amend the proposed terms before another review.',
    ))
    submission['clauses'][0]['decisions']['CR' if joint else 'GC']['decision'] = 'return'
    return run, submission


def test_returned_status_clears_after_revised_review_and_resubmission(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run, original_packet = returned_review(store)
    assert detail(run, store)['matter_status'] == 'returned'
    assert not run['reviewed'] and run['summary']['stale'] and not run['clauses'][0]['confirmed']
    assert gate(run) and next_step(run) == 'negotiate'
    override_clause(run, 'new-amendment', ClauseUpdate(
        expected_version=1, recommendation='escalate', rationale='Narrow the proposed exception.',
        counter_language='Revised proposed wording for specialist review.', approval_roles=['GC'],
    ))
    assert original_packet['stale'] and detail(run, store)['matter_status'] == 'ready_for_review'
    run['summary'].update(text='Revised terms require a new decision.', stale=False, edited=True)
    finish_review(run)
    new_packet = submit_escalation(run, 'counsel-demo')
    assert new_packet['id'] != original_packet['id'] and new_packet['version'] == 2
    assert detail(run, store)['matter_status'] == 'escalated'


def test_returned_has_priority_over_a_joint_pending_decision(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run, submission = returned_review(store, joint=True)
    assert 'FIN' not in submission['clauses'][0]['decisions']
    state = detail(run, store)
    assert state['escalated'] and state['matter_status'] == 'returned'
    assert next_step(run) == 'negotiate'
    assert state['ai_recommendation']['action'] == 'escalate'


@pytest.mark.parametrize('change', ['stale','old_version','unrelated_clause','unrelated_role'])
def test_obsolete_or_irrelevant_returns_do_not_set_returned_status(tmp_path, change):
    store = Store(tmp_path / 'reviews.sqlite3')
    run, submission = returned_review(store)
    if change == 'stale':
        submission['stale'] = True
    elif change == 'old_version':
        run['version'] += 1
    elif change == 'unrelated_clause':
        submission['clauses'][0]['amendment_id'] = 'a-different-clause'
    else:
        submission['clauses'][0]['decisions'] = {'FIN':{'decision':'return'}}
    assert detail(run, store)['matter_status'] != 'returned'


@pytest.mark.parametrize('status', ['needs_configuration','rate_limited','review_required','failed','assessing'])
def test_returned_requires_a_ready_review_and_does_not_mask_processing_failures(tmp_path, status):
    store = Store(tmp_path / 'reviews.sqlite3')
    run, _ = returned_review(store)
    run['status'] = status
    expected = 'processing' if status == 'assessing' else 'failed'
    assert detail(run, store)['matter_status'] == expected


def test_signed_lifecycle_remains_immutable_and_takes_precedence(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run, _ = returned_review(store)
    # Even an inconsistent imported state cannot make a signed review editable.
    run['lifecycle'] = 'signed'
    assert detail(run, store)['matter_status'] == 'signed'
    with pytest.raises(WorkflowError, match='read-only'):
        override_clause(run, 'new-amendment', ClauseUpdate(
            expected_version=1, recommendation='counter', rationale='Changed terms.',
            counter_language='Original wording.',
        ))


def test_archived_escalation_can_be_decided_after_restoring(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    open_submission_evidence(run, 'gc-demo')
    store.save(run)
    store.set_archived(run['id'], True)
    archived = store.get(run['id'])
    request = EscalationDecision(
        amendment_id='new-amendment', actor_id='gc-demo', decision='approve',
        reason='Approve these exact terms.',
    )
    with pytest.raises(WorkflowError, match='Commercial Counsel must restore'):
        decide_escalation(archived, submission['id'], request)
    assert not archived['escalations'][0]['clauses'][0]['decisions']
    assert detail(archived, store)['matter_status'] == 'escalated'

    store.set_archived(run['id'], False)
    restored = store.get(run['id'])
    assert restored['version'] == archived['version']
    accepted = decide_escalation(restored, submission['id'], request)
    assert accepted['decisions']['GC']['decision'] == 'approve'


def test_accepted_escalation_stays_escalated_until_signature_is_recorded(tmp_path):
    from backend.app.workflow import record_lifecycle
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    open_submission_evidence(run, 'gc-demo')
    decide_escalation(run, submission['id'], EscalationDecision(
        amendment_id='new-amendment', actor_id='gc-demo', decision='approve', reason='Approve these exact terms.',
    ))
    state = detail(run, store)
    assert state['matter_status'] == 'escalated'
    assert not state['escalated'] and next_step(run) == 'ready_to_sign'
    assert not state['review_complete']  # The changed Sales summary still needs reconciliation.
    with pytest.raises(WorkflowError, match='Complete review'):
        record_lifecycle(run, 'signed', 'counsel-demo')
    run['summary'].update(text='Approved terms are ready for signature.', stale=False, edited=True)
    with pytest.raises(WorkflowError, match='once the agreement has been signed'):
        record_lifecycle(run, 'negotiated', 'counsel-demo')
    record_lifecycle(run, 'signed', 'counsel-demo')
    assert detail(run, store)['matter_status'] == 'signed'


def test_declined_escalation_keeps_matter_in_progress_and_negotiation_blocked(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    open_submission_evidence(run, 'gc-demo')
    decide_escalation(run, submission['id'], EscalationDecision(
        amendment_id='new-amendment', actor_id='gc-demo', decision='decline', reason='Negotiate another position.',
    ))
    state = detail(run, store)
    assert state['matter_status'] == 'in_progress'
    assert state['next_step'] == 'negotiate' and state['blockers']
    assert not state['can_complete'] and not state['review_complete'] and not run['reviewed']
    override_clause(run, 'new-amendment', ClauseUpdate(
        expected_version=1, recommendation='escalate', rationale='Revise the exception for a fresh decision.',
        counter_language='Narrower proposed wording.', approval_roles=['GC'],
    ))
    assert submission['stale'] and detail(run, store)['matter_status'] == 'ready_for_review'
    run['summary'].update(text='Revised exception needs renewed approval.', stale=False, edited=True)
    finish_review(run)
    submit_escalation(run, 'counsel-demo')
    assert detail(run, store)['matter_status'] == 'escalated'


@pytest.mark.parametrize('case', ['no_packet','stale','old_version','other_clause','other_role','unknown_decision','not_ready'])
def test_signature_requires_relevant_decisions_on_current_terms(tmp_path, case):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    submission['clauses'][0]['decisions'] = {'GC':{'decision':'approve'}}
    if case == 'no_packet':
        run['escalations'] = []
    elif case == 'stale':
        submission['stale'] = True
    elif case == 'old_version':
        run['version'] += 1
    elif case == 'other_clause':
        submission['clauses'][0]['amendment_id'] = 'another-clause'
    elif case == 'other_role':
        submission['clauses'][0]['decisions'] = {'FIN':{'decision':'approve'}}
    elif case == 'unknown_decision':
        submission['clauses'][0]['decisions']['GC']['decision'] = 'unknown'
    else:
        run['status'] = 'failed'
    assert next_step(run) != 'ready_to_sign'


def test_joint_escalation_waits_for_every_decision_and_return_keeps_priority(tmp_path):
    store = Store(tmp_path / 'reviews.sqlite3')
    run = ready_run(store, action='escalate', classification='within_fallback',
                    roles=['CR','FIN'], policy_ref='PB-06', fallback_id='PB-06-B')
    finish_review(run)
    submission = submit_escalation(run, 'counsel-demo')
    submission['clauses'][0]['decisions']['CR'] = {'decision':'approve'}
    assert detail(run, store)['matter_status'] == 'escalated'
    submission['clauses'][0]['decisions']['FIN'] = {'decision':'return'}
    assert detail(run, store)['matter_status'] == 'returned'
    submission['clauses'][0]['decisions']['FIN']['decision'] = 'decline'
    state = detail(run, store)
    assert state['matter_status'] == 'in_progress'
    assert state['next_step'] == 'negotiate'


def test_new_escalation_decisions_cannot_use_return():
    with pytest.raises(ValueError):
        EscalationDecision(amendment_id='new-amendment', actor_id='gc-demo',
                           decision='return', reason='Revise these terms.')
