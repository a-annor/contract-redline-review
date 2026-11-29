"""Matter-level justification stays aligned with current decisions, without model calls."""
from copy import deepcopy
from io import BytesIO

from openpyxl import load_workbook

from backend.app.export import workbook
from backend.app.models import Evidence
from backend.app.store import Store
from backend.app.workflow import detail, next_step_reason, submit_escalation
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


def test_justification_is_in_detail_and_portable_workbook(tmp_path):
    store = Store(tmp_path/'review.sqlite3')
    run = ready_run(store)
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    finish_review(run)
    current = detail(run, store)
    book = load_workbook(BytesIO(workbook(deepcopy(current))))
    rows = dict(row[:2] for row in book['Overview'].values)
    assert rows['Next step reason'] == current['next_step_reason']
