"""Create the three-sheet evaluation report from saved JSON."""
from datetime import datetime
from pathlib import Path
import re
from textwrap import wrap

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

BLUE = '2468F2'
PALE_BLUE = 'F0F5FF'
CHECKER_SOURCE_ERRORS = {
    'Use only supplied source IDs in evidence_ids.',
    'Each verdict must refer only to that item’s declared or context passages.',
}


def source_label(source: dict, run: dict) -> tuple[str, str]:
    kind, location = source['kind'], source['locator']
    if kind == 'policy':
        return 'Negotiation playbook', location
    if kind == 'baseline':
        return 'Standard MSA', location
    if kind in {'metadata', 'tracker'} or source['source_id'] == 'cover_note':
        if kind != 'tracker':
            labels = {'legal_name': 'Merchant', 'halden_entity': 'Contracting entity',
                      'order_form_status': 'Order form', 'cover_note': 'Merchant counsel’s cover note',
                      'estimated_annual_volume_eur': 'Estimated annual volume',
                      'estimated_annual_fees_eur': 'Estimated annual fees', 'mcc': 'MCC'}
            field = location.split('.')[-1]
            location = labels.get(field, field.replace('_', ' ').capitalize())
        origin = run.get('matter', {}).get('metadata_source', '')
        generic = {'Matter metadata', 'Supplied matter record', 'Supplied matter details'}
        name = origin if origin and origin not in generic and not origin.startswith('matters.json:') else 'Deal registry'
        return name, location
    if kind == 'image':
        return source['source_name'], ''
    if kind == 'docx':
        clause = re.match(r'clause\s+(\d+(?:\.\d+)*(?:\([a-z0-9]+\))?)', location, re.I)
        heading = re.match(r'\s*\d+\.\s+[^\n]+', source.get('text', ''))
        location = f'Clause {clause[1]}' if clause else heading[0].strip() if heading else 'Word document'
    elif source.get('page'):
        location = f'Page {source["page"]}'
    return source['source_name'], location


def references(ids: list[str], run: dict) -> str:
    sources = {source['id']: source for source in run['evidence']}
    documents = {}
    for evidence_id in ids:
        if evidence_id not in sources:
            continue
        name, location = source_label(sources[evidence_id], run)
        locations = documents.setdefault(name, [])
        if location and location not in locations:
            locations.append(location)
    return '\n'.join(name + (' · ' + '; '.join(locations) if locations else '')
                     for name, locations in documents.items())


def review_section(section: str) -> str:
    return section.replace('cross_document_flags', 'Supporting observation').replace('uncertainty', 'Uncertainty')


def result_rows(report: dict) -> tuple[list, list]:
    results, findings = [], []
    for matter in report['matters']:
        run = matter['run']
        grounding = matter['grounding']
        sources = {source['id']: source for source in run['evidence']}
        inputs = {item['item_id']: item for item in grounding['inputs']}
        comparison_ids = set((grounding.get('document_reconciliation') or {}).get('source_ids', []))
        verdicts = grounding['items']
        for verdict in verdicts:
            item = inputs[verdict['item_id']]
            section = review_section(item['section'])
            cited = references(item['declared_ids'], run)
            additional = [evidence_id for evidence_id in verdict['evidence_ids']
                          if evidence_id in comparison_ids and evidence_id not in item['declared_ids']]
            comparison = references([evidence_id for evidence_id in additional
                                     if sources.get(evidence_id, {}).get('kind') != 'tracker'], run)
            tracker_names = dict.fromkeys(source_label(sources[evidence_id], run)[0]
                                         for evidence_id in additional
                                         if sources.get(evidence_id, {}).get('kind') == 'tracker')
            extra = '\n'.join(filter(None, [comparison, *(f'{name} · Supplied redline tracker' for name in tracker_names)]))
            checked_sources = f'Cited in review:\n{cited}\n\nAdditional comparison evidence:\n{extra}' if extra else cited
            row = [matter['merchant'], section, item['text'], verdict['status'],
                   verdict['reason'], checked_sources]
            results.append(row)
            if verdict['status'] != 'Supported':
                findings.append(row)
        if error := grounding.get('error'):
            detail = list(dict.fromkeys(
                'The source checker cited evidence outside the supplied sources.'
                if message in CHECKER_SOURCE_ERRORS else message
                for message in error.split('; ')
            ))
            if len(grounding.get('calls', [])) > 1:
                detail.append('The retry also failed.')
            scored = {verdict['item_id'] for verdict in verdicts}
            unscored = [item for item in inputs.values() if item['item_id'] not in scored]
            batch_reason = ' '.join(detail)
            if unscored:
                for item in unscored:
                    cited = references(item['declared_ids'], run)
                    results.append([matter['merchant'], review_section(item['section']), item['text'],
                                    'Not evaluated', batch_reason,
                                    f'Cited sources supplied:\n{cited}' if cited else ''])
                coverage = 'One item remains unscored' if len(unscored) == 1 else f'{len(unscored)} items remain unscored'
                short_reasons = sum('recommendation' in item for item in unscored)
                if short_reasons:
                    noun = 'reason' if short_reasons == 1 else 'reasons'
                    coverage += f', including {short_reasons} short recommendation {noun}'
                detail.append(coverage + '.')
                detail.append('See the Results sheet for the submitted items.')
            row = [matter['merchant'], 'Source-support check', '', 'Not evaluated', ' '.join(detail), '']
            if not unscored:
                results.append(row)
            findings.append(row)
        if not matter['complete']:
            reasons = list(matter['checks']['policy_errors']) + matter['checks']['blocking_extraction_issues']
            if not matter['checks']['summary_available']:
                reasons.append('AI deal summary unavailable.')
            findings.append([matter['merchant'], 'Review completion', '', 'Incomplete',
                             matter.get('error') or '\n'.join(reasons), ''])
    return results, findings


def write_row(sheet, values, *, header=False):
    # Keep document text as text even when it begins with spreadsheet formula syntax.
    sheet.append(["'" + value if isinstance(value, str) and value.startswith(('=', '+', '-', '@'))
                  else value for value in values])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(name='Arial', size=11, color='FFFFFF' if header else '151515', bold=header)
        cell.alignment = Alignment(vertical='top', wrap_text=True)
        if header:
            cell.fill = PatternFill('solid', fgColor=BLUE)
    sheet.row_dimensions[sheet.max_row].height = 46 if header else 25


def detail_sheet(workbook, name, rows, caption):
    sheet = workbook.create_sheet(name)
    sheet.sheet_view.showGridLines = False
    write_row(sheet, [name])
    sheet['A1'].font = Font(name='Arial', size=15, bold=True)
    write_row(sheet, [caption])
    sheet.merge_cells('A2:F2')
    write_row(sheet, [])
    write_row(sheet, ['Matter', 'Review section', 'Explanation checked', 'Result', 'Reason', 'Sources checked'], header=True)
    widths = [30, 24, 65, 20, 65, 60]
    for column, width in zip('ABCDEF', widths):
        sheet.column_dimensions[column].width = width
    for row in rows:
        write_row(sheet, row)
        lines = max(sum(max(1, len(wrap(part, width - 4))) for part in str(value).split('\n'))
                    for value, width in zip(row, widths))
        sheet.row_dimensions[sheet.max_row].height = min(409, max(60, lines * 15 + 12))
    sheet.freeze_panes = 'C5'
    if rows:
        table = Table(displayName=f'{name}Table', ref=f'A4:F{sheet.max_row}')
        table.tableStyleInfo = TableStyleInfo(name='TableStyleLight1', showRowStripes=False)
        sheet.add_table(table)
    return sheet


def write_workbook(report: dict, path: Path) -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Summary'
    sheet.sheet_view.showGridLines = False
    for column, width in zip('ABCDEFG', [34, 21, 21, 22, 27, 29, 22]):
        sheet.column_dimensions[column].width = width
    write_row(sheet, ['Verity review evaluation'])
    sheet['A1'].font = Font(name='Arial', size=15, bold=True)
    completed = report.get('evaluation_finished_at') or report.get('finished_at')
    write_row(sheet, ['Evaluation completed', datetime.fromisoformat(completed).strftime('%d %b %Y %H:%M UTC') if completed else 'In progress'])
    models = report['models']
    traces = [trace for matter in report['matters'] for trace in matter['grounding']['calls']]
    checker = traces[0] if traces else {}
    for label, model, reasoning in [
        ('Review model', models['model'], models['assessment_effort']),
        ('Deal summary model', models['summary_model'], models['summary_effort']),
        ('Source-support checker', checker.get('model', models['model']), checker.get('reasoning_effort', models['assessment_effort'])),
    ]:
        write_row(sheet, [label, model, 'Reasoning', reasoning])
    write_row(sheet, [])
    write_row(sheet, ['How to read Summary'])
    guides = [
        ('AI review prepared', 'Both the AI assessment and deal summary were created.'),
        ('Changes found / reviewed', 'Changes extracted from the markup or tracker, and how many received an AI assessment.'),
        ('Citation checks passed', 'Checks the citation fields in the saved AI output: the source passage exists and its attached text matches. Repeated citations count.'),
        ('Review checks passed', 'Reviews with the required fields, an assessment for each change, and valid playbook conditions and approval routes.'),
        ('Review time (seconds)', 'Time for extraction, assessment, retries and summary. Excludes the separate evaluation check.'),
        ('Source-support check completed', 'The checker returned a result for every explanation submitted.'),
        ('Supported / Unsupported / Unclear', 'The AI checker’s verdict after comparing each explanation with its cited evidence.'),
        ('Explanations checked', 'Recommendation reasons, clause reasoning, supporting observations, uncertainty notes and deal-summary sentences.'),
    ]
    for label, explanation in guides:
        write_row(sheet, [label, explanation])
        sheet.merge_cells(start_row=sheet.max_row, start_column=2, end_row=sheet.max_row, end_column=7)
        sheet.row_dimensions[sheet.max_row].height = 42
    write_row(sheet, [])
    write_row(sheet, ['Basic review checks'])
    if any('recommendations' in matter['checks'] for matter in report['matters']):
        reasons = sum(matter['checks'].get('cited_recommendation_reasons', 0) for matter in report['matters'])
        expected = sum(matter['checks'].get('recommendations', 0) for matter in report['matters'])
        write_row(sheet, ['Cited recommendation reasons', f'{reasons} of {expected}'])
    write_row(sheet, ['Matter', 'AI review prepared', 'Changes found', 'Changes reviewed',
                      'Citation checks passed', 'Review checks passed', 'Review time (seconds)'], header=True)
    sheet.row_dimensions[sheet.max_row].height = 46
    first_review_row = sheet.max_row + 1
    checked = [matter for matter in report['matters'] if matter['run']['clauses']]
    fraction = lambda passed, total: f'{passed} of {total}'
    for matter in report['matters']:
        check = matter['checks']
        write_row(sheet, [matter['merchant'], 'Yes' if matter['complete'] else 'No', check['amendments'], check['assessed'],
                          fraction(check['valid_references'], check['references']) if matter in checked else 'Not checked',
                          fraction(int(not check['policy_errors']), 1) if matter in checked else 'Not checked', matter['seconds']])
        sheet.cell(sheet.max_row, 7).number_format = '0.00'
    write_row(sheet, ['Total', fraction(sum(m['complete'] for m in report['matters']), len(report['matters'])),
                      sum(m['checks']['amendments'] for m in report['matters']),
                      sum(m['checks']['assessed'] for m in report['matters']),
                      fraction(sum(m['checks']['valid_references'] for m in checked), sum(m['checks']['references'] for m in checked)),
                      fraction(sum(not m['checks']['policy_errors'] for m in checked), len(checked)),
                      round(sum(m['seconds'] for m in report['matters']), 2)])
    for cell in sheet[sheet.max_row]:
        cell.fill = PatternFill('solid', fgColor=PALE_BLUE)
        cell.font = Font(name='Arial', size=11, bold=True)
    for row in sheet.iter_rows(min_row=first_review_row, max_row=sheet.max_row, min_col=3, max_col=7):
        for cell in row:
            cell.alignment = Alignment(horizontal='center' if cell.column in (5, 6) else 'right', vertical='top')
        row[-1].number_format = '0.00'
    write_row(sheet, [])
    write_row(sheet, ['Source-support check'])
    write_row(sheet, ['Matter', 'Source-support check completed', 'Supported', 'Unsupported', 'Unclear', 'Explanations checked'], header=True)
    totals = [0, 0, 0]
    for matter in report['matters']:
        outcomes = matter['grounding']['items']
        counts = [sum(item['status'] == status for item in outcomes) for status in ('Supported', 'Unsupported', 'Unclear')]
        totals = [total + count for total, count in zip(totals, counts)]
        write_row(sheet, [matter['merchant'], 'No' if matter['grounding']['error'] else 'Yes', *counts, len(outcomes)])
    write_row(sheet, ['Total', '', *totals, sum(totals)])
    rows, warnings = result_rows(report)
    detail_sheet(workbook, 'Results', rows, 'Every submitted explanation and its result. Use the Result filter to find warnings.')
    detail_sheet(workbook, 'Findings', warnings, 'Unresolved source-support warnings and incomplete checks.')
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
