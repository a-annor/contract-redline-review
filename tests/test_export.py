"""Inspect the generated XLSX, including row-level source mapping and safe text."""
from copy import deepcopy
from io import BytesIO

from openpyxl import load_workbook

from backend.app.export import workbook
from backend.app.models import Evidence
from backend.app.store import Store
from backend.app.workflow import detail
from tests.test_workflow import finish_review, ready_run


CLAUSE_COLUMNS = ('Clause', 'AI assessment', 'AI suggested decision', 'Commercial Counsel decision',
                  'Commercial Counsel comment', 'Sources')


def test_reviewed_workbook_preserves_citations_and_pending_authority(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=['GC'], policy_ref='PB-01')
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    assessment = run['clauses'][0]['assessment']
    assessment['dependent_clauses'] = ['77.1']
    assessment['cross_document_flags'] = ['Synthetic conflicting source']
    run['matter']['cover_note'] = 'Please consider the changes in this markup.'
    run['matter']['merchant']['segment'] = 'Travel'
    run['cover_note_assessment'] = 'The cover note omits the proposed exception.'
    run['cover_note_citations'] = [
        {'evidence_id':'fixture-source', 'quote':'Proposed wording.'},
        {'evidence_id':'other-clause', 'quote':'Different wording.'},
    ]
    run['evidence'].extend([
        {**run['evidence'][-1], 'id': 'second-passage', 'locator': 'clause 99.1, paragraph 4, proposed'},
        {**run['evidence'][-1], 'id': 'other-clause', 'locator': 'clause 99.2, paragraph 5',
         'text': 'Different wording.'},
        {**run['evidence'][-1], 'id': 'prior-terms', 'source_name': 'Signed agreement.pdf', 'kind': 'pdf',
         'locator': 'Prior terms', 'page': 3, 'text': 'Extracted agreement wording.'},
    ])
    assessment['citations'].extend([
        {'evidence_id': 'second-passage', 'quote': 'Proposed wording.'},
        {'evidence_id': 'prior-terms', 'quote': 'Extracted agreement wording.'},
    ])
    run['clauses'][0]['original_assessment'] = deepcopy(assessment)
    run['issues'] = [{'source_id':'missing-fixture', 'message':'Unreadable synthetic page',
                      'blocking':False, 'disposition':'Request replacement', 'owner':'Counsel'}]
    run['summary'].update(
        text='Counsel’s saved summary.', edited=True, evidence_ids=['fixture-source'],
        ai_draft={'text':'AI draft summary.', 'evidence_ids':['prior-terms']},
    )
    finish_review(run)
    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    assert exported.sheetnames == ['Overview', 'Assessment', 'Deal summary']
    overview = list(exported['Overview'].values)
    assert ('Required sign-offs', 'General Counsel', None, None) in overview
    assert not any(row[0] == 'Deal summary' for row in overview)
    assert list(exported['Deal summary'].values) == [
        ('Draft AI deal summary',),
        ('AI draft summary.',),
        ('Sources',),
        ('Signed agreement.pdf · Page 3',),
        ('Commercial Counsel’s deal summary',),
        ('Counsel’s saved summary.',),
    ]
    assert overview[overview.index(('Accept', 'Counter', 'Escalate', 'Reject')) + 1] == (0, 0, 1, 0)
    assert any('Travel' in row for row in overview)
    assessment_sheet = exported['Assessment']
    rows = list(assessment_sheet.values)
    headers = rows.index(CLAUSE_COLUMNS)
    row = dict(zip(rows[headers], rows[headers + 1]))
    assert 'Playbook: PB-01' in row['AI assessment']
    assert row['Sources'].splitlines() == [
        'New contract · Clause 99.1',
        'Negotiation playbook · PB-01 — Limitation of liability (clause 15)',
        'Signed agreement.pdf · Page 3',
    ]
    assert 'Related clauses: 77.1' in row['AI assessment']
    assert 'Synthetic conflicting source' in row['AI assessment']
    assert row['AI suggested decision'] == 'Escalate'
    assert row['Commercial Counsel decision'] == 'Escalate'
    assert row['Commercial Counsel comment'] is None
    assert 'Required sign-off: General Counsel' in row['AI assessment']
    assert 'Outside playbook' in row['AI assessment']
    assert [row[:2] for row in rows[:4]] == [
        ('Cover note', None),
        ('Merchant counsel’s cover note', 'Please consider the changes in this markup.'),
        ('AI assessment', 'The cover note omits the proposed exception.'),
        ('Sources', 'New contract · Clause 99.1, Clause 99.2'),
    ]
    assert assessment_sheet.max_column == len(CLAUSE_COLUMNS)
    assert assessment_sheet.row_dimensions[headers + 2].height > 30


def test_overview_distinguishes_recorded_decision_and_preserves_frozen_escalation(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store, action='escalate', classification='outside_playbook',
                    roles=['GC'], policy_ref='PB-01')
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    finish_review(run)
    run['review_decision'] = {
        'action': 'negotiate', 'reason': 'The terms have changed since the submission.',
        'actor_id': 'counsel-demo', 'version': run['version'],
    }
    run['clauses'][0]['original_assessment']['recommendation'] = 'counter'
    run['clauses'][0]['assessment']['rationale'] = 'Counsel’s clause override.'
    pending_clause = {'clause_ref':'99.1', 'terms':'Proposed wording.', 'roles':['GC'], 'decisions':{}}
    original_decision = {**run['review_decision'], 'action':'escalate', 'reason':'The original terms needed approval.'}
    run['escalations'] = [
        {'id':'old-submission', 'version':run['version'], 'stale':True,
         'clauses':[{**pending_clause, 'counsel_comment':'Please approve the original terms.',
                     'decisions':{'GC': {'decision':'approve', 'reason':'Acceptable for these terms.'}}}],
         'review_decision':original_decision},
        {'id':'legacy-submission', 'version':run['version'], 'stale':True, 'clauses':[pending_clause]},
        {'id':'current-submission', 'version':run['version'], 'stale':False,
         'clauses':[{**pending_clause, 'amendment_id':'new-amendment',
                     'counsel_comment':'Please approve the current terms.',
                     'decisions':{'GC': {'decision':'approve', 'reason':'Approval is limited to these terms.'}}}]},
    ]
    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    assert exported.sheetnames == ['Overview', 'Assessment', 'Deal summary']
    assert list(exported['Deal summary'].values)[:4] == [
        ('Draft AI deal summary',), (run['summary']['text'],),
        ('Sources',), ('New contract · Clause 99.1',),
    ]
    rows = list(exported['Overview'].values)
    assert ('Current next step', 'Ready to sign', None, None) in rows
    assert ('Original AI suggestion', 'Negotiate', None, None) in rows
    assert any(row[0] == 'AI reasoning' and row[1] for row in rows)
    assert ('Final decision (Commercial Counsel)', 'Negotiate', None, None) in rows
    assert ('Decision comment', 'The terms have changed since the submission.', None, None) in rows
    assert ('Commercial Counsel comment', 'Please approve the original terms.', None, None) in rows
    assert ('Clause 99.1', 'Previous terms · review 1', None, None) in rows
    assert ('General Counsel decision', 'Accepted', None, None) in rows
    assert ('General Counsel comment', 'Acceptable for these terms.', None, None) in rows
    assert ('General Counsel comment', 'Approval is limited to these terms.', None, None) in rows
    assert ('General Counsel comment', 'Not recorded', None, None) not in rows
    assert ('General Counsel decision', 'No decision recorded', None, None) not in rows
    clause = dict(zip(CLAUSE_COLUMNS, next(row for row in exported['Assessment'].values if row[0] == 'Clause 99.1')))
    assert clause['AI suggested decision'] == 'Counter'
    assert 'Synthetic fixture' in clause['AI assessment']
    assert 'Counsel’s clause override.' not in clause['AI assessment']
    assert clause['Commercial Counsel decision'] == 'Escalate'
    assert clause['Commercial Counsel comment'] == 'Please approve the current terms.'


def test_untrusted_values_are_text_in_the_saved_workbook(tmp_path):
    store = Store(tmp_path / 'review.sqlite3')
    run = ready_run(store, action='counter')
    run['evidence'] = [Evidence.model_validate(e).model_dump() for e in run['evidence']]
    run['title'] = '=HYPERLINK("https://invalid.example", "Click")'
    run['clauses'][0]['assessment']['counter_language'] = '+SUM(1,2)'
    run['review_decision'] = {'action': 'ready_to_sign', 'reason': '=SUM(1,2)',
                              'actor_id': 'counsel-demo', 'version': run['version']}
    finish_review(run)
    exported = load_workbook(BytesIO(workbook(detail(run, store))))
    overview = exported['Overview']
    assert overview['B2'].data_type == 's'
    assert overview['B2'].value.startswith("'=")
    counter = next(cell for row in exported['Assessment'] for cell in row
                   if isinstance(cell.value, str) and 'Counter wording\n' in cell.value)
    assert counter.data_type == 's' and 'Counter wording\n+SUM(1,2)' in counter.value
    counsel_reason = next(row[1] for row in overview if row[0].value == 'Decision comment')
    assert counsel_reason.data_type == 's' and counsel_reason.value == "'=SUM(1,2)"
