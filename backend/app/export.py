"""Portable reviewed workbook. Untrusted text is written as text, never a formula."""
from collections import Counter
from io import BytesIO
import re
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from .workflow import ACTORS, current_escalations


SIGN_OFF_LABELS = {'approve': 'Accepted', 'decline': 'Declined', 'return': 'Returned'}
XML_ILLEGAL_CHARACTERS = re.compile(r'[\x00-\x08\x0e-\x1f\ud800-\udfff\ufffe\uffff]')


def safe(value):
    if value is None:
        return ''
    if isinstance(value, (int, float)):
        return value
    # Word and PDF text can contain line breaks that Excel's XML cannot store.
    value = XML_ILLEGAL_CHARACTERS.sub('', str(value).replace('\v', '\n').replace('\f', '\n'))
    return "'" + value if value.startswith(('=', '+', '-', '@')) else value


def _citation_parts(source, matter):
    kind = source['kind']
    location = source['locator']
    title = source['source_name']
    if kind == 'policy':
        return 'Negotiation playbook', location
    if kind == 'baseline':
        return 'Standard MSA', location
    if kind in {'metadata', 'tracker'} or source['source_id'] == 'cover_note':
        title = matter.get('metadata_source') or 'Deal registry'
        if title in {'Supplied matter record', 'Supplied matter details', 'Matter metadata'} or title.startswith(('matters.json:', 'Supplied matter record:')):
            title = 'Deal registry'
    if source['source_id'] == 'cover_note':
        return title, 'Merchant counsel’s cover note'
    if kind == 'metadata':
        field = location.rsplit('.', 1)[-1]
        return title, field.removesuffix('_eur').replace('_', ' ').capitalize()
    if kind in {'docx', 'tracker'}:
        clause = re.search(r'\bclause\s+([^,]+)', location, re.I)
        if clause:
            return title, f'Clause {clause[1]}'
    if kind == 'image':
        return title, ''
    if source.get('page'):
        return title, f"Page {source['page']}"
    if kind == 'docx' and re.fullmatch(r'paragraph \d+', location, re.I):
        return title, 'Document body'
    return title, location


def _label(value):
    if value == 'non_negotiable':
        return 'Non-negotiable'
    return value.replace('_', ' ').capitalize() if value else ''


def _append(sheet, values, widths, *, merge_from=None, header=False):
    sheet.append([safe(value) for value in values])
    row_number = sheet.max_row
    if merge_from is not None:
        sheet.merge_cells(start_row=row_number, end_row=row_number,
                          start_column=merge_from, end_column=len(widths))
    section = header and merge_from == 1 and row_number > 1
    lines = 1
    for index, value in enumerate(values):
        cell = sheet.cell(row_number, index + 1)
        cell.alignment = Alignment(vertical='top', wrap_text=True)
        cell.font = Font(name='Arial', size=11, bold=header,
                         color='FFFFFF' if header and not section else '111111')
        if header:
            cell.fill = PatternFill('solid', fgColor='EEF4FF' if section else '2468F2')
        width = sum(widths[index:]) if merge_from == index + 1 else widths[index]
        wrapped = sum(max(1, len(wrap(line, int(width * 0.9))))
                      for line in str(value or '').splitlines())
        lines = max(lines, wrapped)
    sheet.row_dimensions[row_number].height = min(400, 15 * lines + 4)


def _configure(sheet, widths):
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = 'A2'


def _citation_text(sources, ids):
    by_title = {}
    for title, location in dict.fromkeys(sources.get(i, ('Source unavailable', '')) for i in ids):
        sections = by_title.setdefault(title, [])
        if location:
            sections.append(location)
    return '\n'.join(' · '.join(filter(None, (title, ', '.join(sections))))
                     for title, sections in by_title.items())


def _cited_ids(assessment):
    yield from (item['evidence_id'] for item in assessment.get('citations', []))
    for condition in assessment.get('conditions', []):
        yield from condition['evidence_ids']


def _deal_details(matter):
    merchant, deal = matter['merchant'], matter['deal']
    volume = deal.get('estimated_annual_volume_eur')
    rows = [
        ('Merchant group', merchant.get('group')),
        ('Segment', merchant.get('segment')),
        ('MCC', merchant.get('mcc')),
        ('Region', merchant.get('region')),
        ('Contracting entity', deal.get('halden_entity')),
        ('Risk tier', merchant.get('risk_tier')),
        ('Estimated annual volume', f'€{volume:,.0f}' if isinstance(volume, (int, float)) else volume),
        ('Deal stage', deal.get('deal_stage')),
        ('Target signature', deal.get('target_signature_date')),
        ('Account executive', deal.get('account_executive')),
        ('Order form', deal.get('order_form_status')),
    ]
    return [(label, value) for label, value in rows if value is not None and value != '']


def _overview(sheet, run, sources, roles):
    widths = [29, 33, 33, 53]
    _configure(sheet, widths)

    def field(label, value):
        _append(sheet, [label, value], widths, merge_from=2)

    def heading(title):
        _append(sheet, [title], widths, merge_from=1, header=True)

    heading(run['merchant_name'])
    field('Run title', run['title'])
    original_suggestion = run.get('ai_recommendation')
    if original_suggestion:
        field('Original AI suggestion', _label(original_suggestion['action']) or 'Undetermined')
        if original_suggestion.get('reason'):
            field('AI reasoning', original_suggestion['reason'])
    else:
        field('Original AI suggestion', 'Unavailable')
    counsel = run.get('review_decision') or {}
    recorded = counsel.get('action')
    field('Final decision (Commercial Counsel)', _label(recorded) or 'Not recorded')
    if not recorded or recorded != run['next_step']:
        field('Current next step', _label(run['next_step']) or 'Needs further review')
    field('Next step reason', run['next_step_reason'])
    if counsel.get('reason'):
        field('Decision comment', counsel['reason'])
    if run['required_roles']:
        field('Required sign-offs', ', '.join(roles.get(role, role) for role in run['required_roles']))

    heading('Clause decision counts')
    counts = Counter(clause.get('effective_action', clause['assessment']['recommendation'])
                     for clause in run['clauses'])
    decisions = ('accept', 'counter', 'escalate', 'reject')
    _append(sheet, [_label(decision) for decision in decisions], widths, header=True)
    _append(sheet, [counts[decision] for decision in decisions], widths)
    if counts[None]:
        field('Undetermined', counts[None])

    details = _deal_details(run['matter'])
    if details:
        heading('Deal details')
        for index in range(0, len(details), 2):
            pair = details[index:index + 2]
            _append(sheet, [value for row in pair for value in row], widths)

    submissions = sorted(reversed(run['escalations']), key=lambda request: request['stale'])
    if submissions:
        heading('Escalation requests')
    for submission in submissions:
        previous = submission['stale'] or submission['version'] != run['version']
        for clause in submission['clauses']:
            status = f"Previous terms · review {submission['version']}" if previous else 'Submitted for sign-off'
            field(f"Clause {clause['clause_ref']}", status)
            field('Submitted wording', clause['terms'])
            comment = clause.get('counsel_comment')
            reason = (submission.get('review_decision') or {}).get('reason') or clause.get('rationale')
            if comment or reason:
                field('Commercial Counsel comment' if comment else 'Escalation reason', comment or reason)
            if not previous:
                pending = [roles.get(role, role) for role in clause['roles'] if not clause['decisions'].get(role)]
                if pending:
                    field('Awaiting sign-off', ', '.join(pending))
            for role in clause['roles']:
                name = roles.get(role, role)
                decision = clause['decisions'].get(role)
                if not decision:
                    continue
                status = SIGN_OFF_LABELS.get(decision['decision'], _label(decision['decision']))
                field(f'{name} decision', status)
                reason = decision.get('reason')
                if reason:
                    field(f'{name} comment', reason)
            assessment = clause.get('assessment', {})
            ids = [item['evidence_id'] for item in clause.get('citations', [])]
            field('Sources', _citation_text(sources, [*ids, *_cited_ids(assessment)]))


def _ai_assessment_text(assessment, roles):
    if not assessment:
        return 'Unavailable'
    notes = [assessment['actual_change'], assessment['rationale'], _label(assessment['classification'])]
    if assessment['policy_refs']:
        notes.append(f"Playbook: {', '.join(assessment['policy_refs'])}")
    condition_status = {True: 'Met', False: 'Not met', None: 'Unknown'}
    for condition in assessment['conditions']:
        notes.append(f"{condition_status[condition['met']]} · {condition['description']}")
    if assessment['recommendation'] == 'counter' and assessment['counter_language']:
        notes.append(f"Counter wording\n{assessment['counter_language']}")
    if assessment['approval_roles']:
        names = ', '.join(roles.get(role, role) for role in assessment['approval_roles'])
        notes.append(f'Required sign-off: {names}')
    if assessment['dependent_clauses']:
        notes.append(f"Related clauses: {', '.join(assessment['dependent_clauses'])}")
    notes.extend(assessment['cross_document_flags'])
    notes.extend(assessment['uncertainty'])
    return '\n\n'.join(filter(None, notes))


def _assessment_sheet(sheet, run, sources, roles):
    widths = [21, 48, 20, 23, 32, 38]
    _configure(sheet, widths)
    sheet.freeze_panes = 'B2'

    def field(label, value):
        _append(sheet, [label, value], widths, merge_from=2)

    _append(sheet, ['Cover note'], widths, merge_from=1, header=True)
    cover_note = run['matter'].get('cover_note')
    if cover_note:
        field('Merchant counsel’s cover note', cover_note)
    if run['cover_note_assessment']:
        field('AI assessment', run['cover_note_assessment'])
    cover_note_sources = run.get('cover_note_citations', [])
    if cover_note_sources:
        field('Sources', _citation_text(sources, (c['evidence_id'] for c in cover_note_sources)))
    if not cover_note and not run['cover_note_assessment'] and not cover_note_sources:
        field('Merchant counsel’s cover note', 'Not supplied')

    _append(sheet, ['Clause review'], widths, merge_from=1, header=True)
    _append(sheet, ['Clause', 'AI assessment', 'AI suggested decision', 'Commercial Counsel decision',
                    'Commercial Counsel comment', 'Sources'],
            widths, header=True)
    submitted_clauses = {
        clause['amendment_id']: clause
        for submission in current_escalations(run)
        for clause in submission['clauses']
    }
    for clause in run['clauses']:
        amendment = clause['amendment']
        assessment = clause['assessment']
        original = clause.get('original_assessment')
        suggested = (_label(original['recommendation']) or 'Undetermined') if original else 'Unavailable'
        confirmed = (_label(assessment['recommendation']) or 'Undetermined') if clause['confirmed'] else 'Pending'
        submitted = submitted_clauses.get(amendment['id'])
        counsel_comment = (submitted or {}).get('counsel_comment') or clause.get('counsel_comment')
        if not counsel_comment and original and assessment != original:
            # Older reviews stored the clause override's reason in the edited assessment.
            counsel_comment = assessment['rationale']
        counsel_notes = [counsel_comment]
        counter = assessment['counter_language']
        if assessment['recommendation'] == 'counter' and counter and counter != (original or {}).get('counter_language'):
            counsel_notes.append(f'Counter wording\n{counter}')
        label = '\n'.join(filter(None, (f"Clause {amendment['clause_ref']}", amendment['clause_title'])))
        _append(sheet, [label, _ai_assessment_text(original, roles), suggested, confirmed,
                        '\n\n'.join(filter(None, counsel_notes)),
                        _citation_text(sources, _cited_ids(original or assessment))], widths)


def workbook(run):
    book = Workbook()
    overview = book.active
    overview.title = 'Overview'
    assessment = book.create_sheet('Assessment')
    summary = book.create_sheet('Deal summary')
    roles = {actor['role']: actor['name'] for actor in ACTORS}
    sources = {source['id']: _citation_parts(source, run['matter']) for source in run['evidence']}
    _overview(overview, run, sources, roles)
    _assessment_sheet(assessment, run, sources, roles)
    widths = [118]
    _configure(summary, widths)
    saved_summary = run['summary']
    draft = saved_summary.get('ai_draft')
    if draft is None and not saved_summary.get('edited'):
        draft = saved_summary
    _append(summary, ['Draft AI deal summary'], widths, header=True)
    _append(summary, [(draft or {}).get('text') or 'Unavailable'], widths)
    citations = _citation_text(sources, (draft or {}).get('evidence_ids', []))
    if citations:
        _append(summary, ['Sources'], widths, header=True)
        _append(summary, [citations], widths)
    _append(summary, ['Commercial Counsel’s deal summary'], widths, header=True)
    _append(summary, [saved_summary['text']], widths)
    out = BytesIO()
    book.save(out)
    return out.getvalue()
