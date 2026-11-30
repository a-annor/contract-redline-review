"""Matter-level justification stays aligned with current decisions, without model calls."""
from copy import deepcopy
from io import BytesIO

from openpyxl import load_workbook

from backend.app.export import workbook
from backend.app.models import Evidence
from backend.app.store import Store
from backend.app.workflow import confirm_clause, detail, next_step, next_step_reason, submit_escalation
from tests.test_workflow import finish_review, ready_run


def test_justification_follows_pending_joint_roles_and_recorded_decisions(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=['CR', 'FIN'], policy_ref='PB-06')
    finish_review(run)
    packet = submit_escalation(run, 'counsel-demo')
    assert '99.1' in next_step_reason(run)
    assert 'Credit Risk' in next_step_reason(run) and 'Finance (Pricing)' in next_step_reason(run)
    packet['clauses'][0]['decisions']['CR'] = {'decision':'approve'}
    assert 'Credit Risk' not in next_step_reason(run)
    assert 'Finance (Pricing)' in next_step_reason(run)
    packet['clauses'][0]['decisions']['FIN'] = {'decision':'decline'}
    assert 'Revised terms' in next_step_reason(run) and '99.1' in next_step_reason(run)


def test_matter_reason_keeps_counter_visible_during_and_after_sign_off(tmp_path):
    run = ready_run(Store(tmp_path/'review.sqlite3'), action='escalate',
                    classification='outside_playbook', roles=['GC'], policy_ref='PB-01')
    counter = deepcopy(run['clauses'][0])
    counter['amendment'].update(id='notice-period', clause_ref='21.4')
    counter['assessment'].update(amendment_id='notice-period', recommendation='counter', approval_roles=[],
                                 counter_language='Give both parties 60 days’ written notice.')
    run['clauses'].append(counter)
    finish_review(run)
    confirm_clause(run, 'notice-period')
    packet = submit_escalation(run, 'counsel-demo')

    assert next_step(run) == 'escalate'
    assert 'Clause 99.1 needs sign-off from General Counsel.' in next_step_reason(run)
    assert 'Counter clause 21.4 (outside the playbook) with ‘Give both parties 60 days’ written notice.’' in next_step_reason(run)

    packet['clauses'][0]['decisions']['GC'] = {'decision': 'approve'}
    assert next_step(run) == 'negotiate'
    assert 'Counter clause 21.4' in next_step_reason(run)
    assert 'Give both parties 60 days’ written notice.' in next_step_reason(run)
    assert '99.1' not in next_step_reason(run)


def test_justification_distinguishes_unknown_and_acceptable_positions(tmp_path):
    run = ready_run(Store(tmp_path/'review.sqlite3'))
    assert 'All proposed changes are acceptable' in next_step_reason(run)
    run['issues'] = [{'blocking':True}]
    assert 'readiness cannot be established' in next_step_reason(run)
    run['issues'] = []
    run['status'] = 'failed'
    assert 'completed assessment is needed' in next_step_reason(run)


def test_negotiation_justification_names_the_action_and_material_change(tmp_path):
    run = ready_run(Store(tmp_path/'review.sqlite3'), action='counter', classification='outside_playbook')
    run['clauses'][0]['assessment']['actual_change'] = 'Raises the liability cap to €2m.'
    reason = next_step_reason(run)
    assert 'Counter clause 99.1' in reason
    assert 'outside the playbook' in reason
    assert 'Raises the liability cap to €2m.' in reason


def test_long_counter_keeps_its_full_qualifiers_in_clause_review(tmp_path):
    run = ready_run(Store(tmp_path/'review.sqlite3'), action='counter', classification='outside_playbook')
    clause = run['clauses'][0]
    original = 'Give notice using the agreed contact list and secure delivery address. ' * 3
    clause['amendment']['original_text'] = original
    clause['assessment'].update(counter_language=original, actual_change='Removes the secure delivery requirement.')
    reason = next_step_reason(run)
    assert 'by restoring the original wording' in reason
    assert 'Merchant request recorded as ‘Removes the secure delivery requirement’' in reason
    assert original.strip() not in reason


def test_justification_is_in_detail_and_portable_workbook(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = ready_run(store)
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    finish_review(run)
    current = detail(run, store)
    book = load_workbook(BytesIO(workbook(deepcopy(current))))
    rows = dict(row[:2] for row in book['Overview'].values)
    assert rows['Next step reason'] == current['next_step_reason']
