"""Portable reviewed workbook. Untrusted text is written as text, never a formula."""
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter


def safe(value):
    if value is None:
        return ''
    value = str(value)
    return "'" + value if value.startswith(('=', '+', '-', '@')) else value


def workbook(run):
    book = Workbook()
    book.remove(book.active)
    decision = run.get('review_decision') or {}
    counsel_action = decision.get('action')
    event_columns = ['Time UTC', 'Actor', 'Action', 'Version', 'Detail']
    sheets = {
        'Matter': [['Field', 'Value'], ['Run', run['title']], ['Merchant', run['merchant_name']],
            ['Current date', run['current_date']], ['Review version', run['version']],
            ['Matter status', run.get('matter_status', 'in_progress').replace('_', ' ').capitalize()],
            ['Next step', run['next_step'] or 'Needs further review'],
            ['Next step justification', run['next_step_reason']],
            ['Counsel decision', counsel_action.replace('_', ' ').capitalize() if counsel_action else None],
            ['Counsel reason', decision.get('reason')],
            ['Pending roles', ', '.join(run['required_roles'])],
            ['Deal summary', run['summary']['text']], ['Summary evidence IDs', ', '.join(run['summary']['evidence_ids'])],
            ['Cover note assessment', run['cover_note_assessment']],
            ['Cover note citations', '\n'.join(f"{c['evidence_id']}: {c['quote']}" for c in run.get('cover_note_citations', []))]],
        'Clauses': [['Clause', 'Original', 'Proposed', 'Actual change', 'Classification', 'Recommendation', 'Effective action', 'Rationale', 'Conditions', 'Counter wording (generated)', 'Escalation roles', 'Uncertainty', 'Policy references', 'Cited evidence and excerpts', 'Dependent clauses', 'Cross-document flags']],
        'Evidence': [['Evidence ID', 'Source', 'Filename', 'Location', 'Method', 'Passage', 'Source version']],
        'Escalations': [['Submission', 'Version', 'Stale', 'Clause', 'Terms', 'Required roles', 'Counsel reason', 'Decisions']],
        'User history': [event_columns],
        'Processing': [event_columns],
        'Processing issues': [['Source', 'Issue', 'Material', 'Disposition', 'Owner']],
    }
    evidence = {e['id']: e for e in run['evidence']}
    for c in run['clauses']:
        a, x = c['amendment'], c['assessment']
        sheets['Clauses'].append([a['clause_ref'], a['original_text'], a['proposed_text'], x['actual_change'],
            x['classification'], x['recommendation'], c['effective_action'], x['rationale'],
            '\n'.join(f"{v['description']}: {v['met']}" for v in x['conditions']),
            x['counter_language'], ', '.join(x['approval_roles']), '\n'.join(x['uncertainty']),
            ', '.join(x['policy_refs']),
            '\n'.join(f"{c['evidence_id']} | {evidence.get(c['evidence_id'], {}).get('source_name', '')} | {evidence.get(c['evidence_id'], {}).get('locator', '')}: {c['quote']}" for c in x['citations']),
            ', '.join(x['dependent_clauses']), '\n'.join(x['cross_document_flags'])])
    for e in run['evidence']:
        sheets['Evidence'].append([e['id'], e['source_name'], e['filename'], e['locator'], e['extraction_method'], e['text'], e['source_hash']])
    for submission in run['escalations']:
        counsel_reason = (submission.get('review_decision') or {}).get('reason')
        for c in submission['clauses']:
            decisions = '; '.join(f"{role}: {d['decision']} ({d['reason']})" for role,d in c['decisions'].items())
            sheets['Escalations'].append([submission['id'], submission['version'], submission['stale'],
                c['clause_ref'], c['terms'], ', '.join(c['roles']), counsel_reason, decisions or 'Pending'])
    for issue in run['issues']:
        sheets['Processing issues'].append([issue['source_id'], issue['message'], issue['blocking'], issue.get('disposition'), issue.get('owner')])
    for event in run['events']:
        sheet_name = 'Processing' if event['actor_id'] in {'agent', 'system'} else 'User history'
        sheets[sheet_name].append([event['at'], event['actor_id'], event['action'], event['version'], event['detail']])
    for name, rows in sheets.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append([safe(v) for v in row])
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(color='FFFFFF', bold=True)
            cell.fill = PatternFill('solid', fgColor='173C40')
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical='top', wrap_text=True)
        for i in range(1, sheet.max_column+1):
            sheet.column_dimensions[get_column_letter(i)].width = 24 if i == 1 else 46
    out = BytesIO()
    book.save(out)
    return out.getvalue()
