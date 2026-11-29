"""Inspect the generated XLSX, including row-level source mapping and safe text."""
from io import BytesIO

from openpyxl import load_workbook

from backend.app.export import workbook
from backend.app.models import Evidence
from backend.app.store import Store
from backend.app.workflow import detail
from tests.test_workflow import finish_review, ready_run


def test_reviewed_workbook_preserves_citations_and_pending_authority(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=['GC'], policy_ref='PB-01')
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    assessment = run['clauses'][0]['assessment']
    assessment['dependent_clauses'] = ['77.1']
    assessment['cross_document_flags'] = ['Synthetic conflicting source']
    run['cover_note_citations'] = [{'evidence_id':'fixture-source', 'quote':'Proposed wording.'}]
    run['issues'] = [{'source_id':'missing-fixture', 'message':'Unreadable synthetic page',
                      'blocking':False, 'disposition':'Request replacement', 'owner':'Counsel'}]
    finish_review(run)
    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    rows = list(exported['Clauses'].values)
    row = dict(zip(rows[0], rows[1]))
    assert row['Policy references'] == 'PB-01'
    assert 'fixture-source | New contract | clause 99.1: Proposed wording.' in row['Cited evidence and excerpts']
    assert row['Dependent clauses'] == '77.1'
    assert row['Cross-document flags'] == 'Synthetic conflicting source'
    assert row['Effective action'] == 'escalate'
    matter = dict(list(exported['Matter'].values)[1:])
    assert matter['Pending roles'] == 'GC'
    assert matter['Counsel decision'] is None
    assert matter['Counsel reason'] is None
    assert matter['Summary evidence IDs'] == 'fixture-source'
    assert 'fixture-source: Proposed wording.' in matter['Cover note citations']
    issues = list(exported['Processing issues'].values)
    assert issues[1][3:] == ('Request replacement', 'Counsel')


def test_workbook_separates_audits_and_exports_frozen_counsel_reason(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=['GC'], policy_ref='PB-01')
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    finish_review(run)
    run['review_decision'] = {
        'action': 'negotiate', 'reason': 'The terms have changed since the submission.',
        'actor_id': 'counsel-demo', 'version': run['version'],
    }
    pending_clause = {'clause_ref':'99.1', 'terms':'Proposed wording.', 'roles':['GC'], 'decisions':{}}
    original_decision = {**run['review_decision'], 'action':'escalate', 'reason':'The original terms needed approval.'}
    run['escalations'] = [
        {'id':'old-submission', 'version':run['version'], 'stale':True, 'clauses':[pending_clause],
         'review_decision':original_decision},
        {'id':'legacy-submission', 'version':run['version'], 'stale':True, 'clauses':[pending_clause]},
    ]
    store.event(run, 'agent', 'review_prepared', 'Generated proposal')
    store.event(run, 'counsel-demo', 'review_completed', 'Confirmed clauses')
    store.event(run, 'system', 'validation_completed', 'Checked references')

    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    matter = dict(list(exported['Matter'].values)[1:])
    assert matter['Next step'] == 'escalate'
    assert matter['Counsel decision'] == 'Negotiate'
    assert matter['Counsel reason'] == 'The terms have changed since the submission.'
    columns, original, legacy = list(exported['Escalations'].values)
    assert dict(zip(columns, original))['Counsel reason'] == 'The original terms needed approval.'
    assert dict(zip(columns, legacy))['Counsel reason'] is None
    assert [row[2] for row in list(exported['User history'].values)[1:]] == ['run_created', 'review_completed']
    assert [row[2] for row in list(exported['Processing'].values)[1:]] == ['review_prepared', 'validation_completed']


def test_untrusted_values_are_text_in_the_saved_workbook(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store)
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    run['title'] = '=HYPERLINK("https://invalid.example", "Click")'
    run['clauses'][0]['assessment']['counter_language'] = '+SUM(1,2)'
    run['review_decision'] = {'action': 'ready_to_sign', 'reason': '=SUM(1,2)',
                              'actor_id': 'counsel-demo', 'version': run['version']}
    finish_review(run)
    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    assert exported['Matter']['B2'].data_type == 's'
    assert exported['Matter']['B2'].value.startswith("'=")
    counter = next(exported['Clauses'].iter_rows(min_row=2))[9]
    assert counter.data_type == 's' and counter.value == "'+SUM(1,2)"
    counsel_reason = next(value for label, value in exported['Matter'].iter_rows() if label.value == 'Counsel reason')
    assert counsel_reason.data_type == 's' and counsel_reason.value == "'=SUM(1,2)"
