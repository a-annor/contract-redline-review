"""The report stays faithful to saved results and can be rebuilt without API access."""
import json
from pathlib import Path
from unittest.mock import Mock

from openpyxl import load_workbook

import run as runner
from workbook import write_workbook

REFERENCE = Path(__file__).parent / 'results/results.json'


def test_workbook_preserves_results_warnings_and_citation_locations(tmp_path):
    report = json.loads(REFERENCE.read_text())
    before = json.dumps(report, sort_keys=True)
    target = tmp_path / 'evaluation.xlsx'
    write_workbook(report, target)
    book = load_workbook(target)
    assert book.sheetnames == ['Summary', 'Results', 'Findings']
    expected = sum(max(len(m['grounding']['inputs']), len(m['grounding']['items']) + bool(m['grounding']['error']))
                   for m in report['matters'])
    assert book['Results'].max_row - 4 == expected
    expected_warnings = sum(item['status'] == 'Unsupported' for m in report['matters'] for item in m['grounding']['items'])
    assert sum(row[3].value == 'Unsupported' for row in book['Results'].iter_rows(min_row=5)) == expected_warnings
    assert 'ResultsTable' in book['Results'].tables
    assert 'FindingsTable' in book['Findings'].tables
    assert all(not sheet.conditional_formatting for sheet in book)
    assert all(cell.data_type != 'f' for sheet in book for row in sheet for cell in row)
    assert json.dumps(report, sort_keys=True) == before
    sources = '\n'.join(str(row[5].value) for row in book['Results'].iter_rows(min_row=5))
    assert 'Page 1' in sources and '.docx' in sources and 'Clause ' in sources


def test_citation_labels_preserve_custom_records_and_word_sections():
    from workbook import source_label
    name, location = source_label({'kind': 'metadata', 'source_id': 'metadata', 'locator': 'merchant.mcc'},
                                  {'matter': {'metadata_source': 'Deal system'}})
    assert (name, location) == ('Deal system', 'MCC')
    assert source_label({'kind': 'docx', 'source_id': 'word', 'source_name': 'Terms.docx',
                         'locator': 'paragraph 7', 'text': '9. AUDIT'}, {}) == ('Terms.docx', '9. AUDIT')


def test_report_only_does_not_load_credentials_or_run_models(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, 'OUTPUT', tmp_path)
    monkeypatch.setattr(runner, 'Settings', Mock(side_effect=AssertionError('No API configuration needed.')))
    monkeypatch.setattr(runner, 'judge', Mock(side_effect=AssertionError('No model calls.')))
    monkeypatch.setattr('sys.argv', ['run.py', '--report-only', '--input', str(REFERENCE)])
    runner.main()
    assert (tmp_path / 'evaluation.xlsx').exists()
    assert json.loads((tmp_path / 'results.json').read_text()) == json.loads(REFERENCE.read_text())


def minimal_report(*, complete=True):
    def source(identifier, kind, name, locator):
        return {'id': identifier, 'kind': kind, 'source_id': identifier,
                'source_name': name, 'locator': locator}
    amendment = {'id': 'change-x', 'clause_ref': '9.2', 'clause_title': 'Audit'}
    return {'matters': [{
        'merchant': 'Example Ltd', 'complete': complete, 'error': None,
        'checks': {'policy_errors': [], 'blocking_extraction_issues': [], 'summary_available': True},
        'run': {
            'amendments': [amendment],
            'clauses': [{'amendment': amendment, 'assessment': {'citations': [{'evidence_id': 'declared'}]}}],
            'evidence': [source('declared', 'policy', 'playbook.md', 'Audit policy'),
                         source('comparison', 'docx', 'markup.docx', 'clause 9.2'),
                         source('tracker', 'tracker', 'tracker.json', 'redlines[0]'),
                         source('unrelated', 'policy', 'playbook.md', 'Unrelated policy')],
        },
        'events': [],
        'grounding': {
            'inputs': [{'item_id': 'one', 'section': 'Supporting observation',
                        'text': 'A change is absent from the tracker.', 'declared_ids': ['declared']}],
            'items': [{'item_id': 'one', 'status': 'Unsupported', 'reason': 'Compare the records.',
                       'evidence_ids': ['declared', 'comparison', 'tracker', 'unrelated']}],
            'error': None, 'document_reconciliation': {'source_ids': ['comparison', 'tracker']},
        },
    }]}


def test_result_sources_distinguish_declared_and_comparison_evidence():
    from workbook import result_rows
    report = minimal_report()
    before = json.dumps(report, sort_keys=True)
    results, findings = result_rows(report)
    sources = results[0][5]
    assert sources.startswith('Cited in review:\nNegotiation playbook · Audit policy')
    assert 'Additional comparison evidence:\nmarkup.docx · Clause 9.2' in sources
    assert 'Deal registry · Supplied redline tracker' in sources
    assert 'Unrelated policy' not in sources
    assert findings[0] == results[0]
    assert json.dumps(report, sort_keys=True) == before


def test_successful_retry_history_does_not_add_duplicate_findings():
    from workbook import result_rows
    report = minimal_report()
    report['matters'][0]['grounding']['items'][0]['status'] = 'Supported'
    report['matters'][0]['events'] = [{'action': 'validation_completed', 'attempt': 1, 'errors': [
        'change-x: name the exact fallback ID or G4 relied on.',
    ]}]
    before = json.dumps(report, sort_keys=True)
    results, findings = result_rows(report)
    assert len(results) == 1 and results[0][3] == 'Supported'
    assert findings == []
    assert json.dumps(report, sort_keys=True) == before


def test_failed_checker_batch_explains_unscored_items_and_retry():
    from workbook import result_rows
    report = minimal_report()
    grounding = report['matters'][0]['grounding']
    grounding['inputs'].append({
        'item_id': 'short', 'section': 'Clause 9.2 / Recommendation reason',
        'text': 'The audit exceeds the fallback.', 'declared_ids': ['declared'], 'recommendation': 'counter',
    })
    grounding.update(items=[], calls=[{'attempt': 1}, {'attempt': 2}], error=(
        'Use only supplied source IDs in evidence_ids.; '
        'Each verdict must refer only to that item’s declared or context passages.'))
    results, findings = result_rows(report)
    reason = 'The source checker cited evidence outside the supplied sources. The retry also failed.'
    assert results == [
        ['Example Ltd', 'Supporting observation', 'A change is absent from the tracker.',
         'Not evaluated', reason, 'Cited sources supplied:\nNegotiation playbook · Audit policy'],
        ['Example Ltd', 'Clause 9.2 / Recommendation reason', 'The audit exceeds the fallback.',
         'Not evaluated', reason, 'Cited sources supplied:\nNegotiation playbook · Audit policy'],
    ]
    assert findings == [[
        'Example Ltd', 'Source-support check', '', 'Not evaluated',
        f'{reason} 2 items remain unscored, including 1 short recommendation reason. '
        'See the Results sheet for the submitted items.', '',
    ]]


def test_incomplete_review_remains_a_finding_without_retry_duplicates():
    from workbook import result_rows
    report = minimal_report(complete=False)
    report['matters'][0]['grounding']['items'][0]['status'] = 'Supported'
    report['matters'][0]['events'] = [{'action': 'validation_completed', 'attempt': 1, 'errors': [
        'change-x: name the exact fallback ID or G4 relied on.',
    ]}]
    _, findings = result_rows(report)
    assert len(findings) == 1
    assert findings[0][1] == 'Review completion' and findings[0][3] == 'Incomplete'
