"""Tests for the report's bookkeeping and attribution, using small generic fixtures."""
from copy import deepcopy
from unittest.mock import Mock

from grounding import document_reconciliation, judge, review_items
from run import automatic_checks, reevaluate_saved


def fixture():
    assessment = {
        'amendment_id': 'change', 'actual_change': 'Changes a term.', 'materiality': 'low',
        'classification': 'within_standard', 'recommendation': 'accept',
        'rationale': 'The agreement uses this wording.',
        'citations': [{'evidence_id': 'wording', 'quote': 'Original term.'},
                      {'evidence_id': 'rule', 'quote': 'Standard term.'}],
        'rationale_citations': [{'evidence_id': 'rule', 'quote': 'Standard term.'}],
        'policy_refs': [], 'conditions': [], 'approval_roles': [],
        'cross_document_flags': [], 'uncertainty': [], 'fallback_id': None,
    }
    return {
        'matter': {'merchant': {}, 'deal': {}, 'cover_note': ''},
        'amendments': [{'id': 'change', 'clause_ref': '1', 'evidence_ids': ['wording']}],
        'evidence': [
            {'id': 'wording', 'kind': 'tracker', 'source_id': 'tracker', 'text': 'Original term.', 'source_name': 'Agreement', 'locator': 'Clause 1'},
            {'id': 'rule', 'kind': 'policy', 'source_id': 'policy', 'text': 'Standard term.', 'source_name': 'Policy', 'locator': 'Rule'},
        ],
        'clauses': [{'amendment': {'clause_ref': '1', 'evidence_ids': ['wording']}, 'assessment': assessment}],
        'facts': [], 'summary': {'ai_draft': {'text': 'A short summary.', 'evidence_ids': ['rule']}}, 'issues': [],
    }


def test_exact_quote_check_detects_altered_source_text():
    run = fixture()
    assert automatic_checks(run)['valid_references'] == automatic_checks(run)['references']
    run['clauses'][0]['assessment']['rationale_citations'][0]['quote'] = 'Invented term.'
    check = automatic_checks(run)
    assert check['valid_references'] == check['references'] - 1


def test_recommendation_reason_has_its_own_grounding_item_and_references():
    run = fixture()
    before = automatic_checks(run)
    assert before['recommendations'] == 1
    assert before['cited_recommendation_reasons'] == 0
    reason = {'text': 'The proposal uses the standard term.',
              'citations': [{'evidence_id': 'wording', 'quote': 'Original term.'}]}
    run['clauses'][0]['assessment']['recommendation_reason'] = reason
    checks = automatic_checks(run)
    assert checks['cited_recommendation_reasons'] == 1
    assert checks['references'] == before['references'] + 1
    items = review_items(run)
    assert items[0]['declared_ids'] == ['rule']
    assert items[1] == {'item_id': 'clause-1-recommendation-reason',
                        'section': 'Clause 1 / Recommendation reason',
                        'text': reason['text'], 'declared_ids': ['wording'], 'context_ids': [],
                        'decision': None, 'recommendation': 'accept'}
    reason['citations'][0]['quote'] = 'Invented wording.'
    assert automatic_checks(run)['valid_references'] == checks['valid_references'] - 1


def test_missing_and_duplicate_amendments_are_not_coverage():
    run = fixture()
    assert automatic_checks(run)['coverage']
    run['amendments'].append({'id': 'second', 'clause_ref': '2', 'evidence_ids': []})
    assert not automatic_checks(run)['coverage']
    run['clauses'].append(deepcopy(run['clauses'][0]))
    assert not automatic_checks(run)['coverage']


def test_unknown_summary_reference_fails_reference_check():
    run = fixture()
    run['summary']['ai_draft']['evidence_ids'] = ['not-a-source']
    assert automatic_checks(run)['invalid_summary_references'] == ['not-a-source']


def summary_findings():
    return [
        {'text': 'The proposal changes the term.',
         'citations': [{'evidence_id': 'wording', 'quote': 'Original term.'}]},
        {'text': 'The policy permits the standard wording.',
         'citations': [{'evidence_id': 'rule', 'quote': 'Standard term.'}]},
    ]


def test_summary_sentences_keep_separate_sources_without_duplicate_whole_summary():
    run = fixture()
    run['summary']['ai_draft']['findings'] = summary_findings()
    items = [item for item in review_items(run) if item['section'].startswith('Deal summary')]
    assert [item['item_id'] for item in items] == ['summary-1', 'summary-2']
    assert [item['declared_ids'] for item in items] == [['wording'], ['rule']]
    assert all(item['context_ids'] == [] for item in items)
    assert items[0]['text'] == summary_findings()[0]['text']


def test_summary_source_checks_count_each_sentence_reference_once():
    run = fixture()
    before = automatic_checks(run)
    run['summary']['ai_draft']['findings'] = summary_findings()
    # The combined list is only an index once sentence-level sources are available.
    run['summary']['ai_draft']['evidence_ids'] = ['wording', 'rule']
    checks = automatic_checks(run)
    assert checks['references'] == before['references'] - 1 + 2
    assert checks['valid_references'] == checks['references']
    assert not checks['invalid_summary_references']


def test_summary_sentence_unknown_reference_is_invalid():
    run = fixture()
    run['summary']['ai_draft']['findings'] = summary_findings()
    citation = run['summary']['ai_draft']['findings'][0]['citations'][0]
    citation['evidence_id'] = 'not-a-source'
    checks = automatic_checks(run)
    assert citation in checks['invalid_references']
    assert checks['valid_references'] == checks['references'] - 1


def test_summary_sentence_altered_or_empty_source_text_is_invalid():
    run = fixture()
    run['summary']['ai_draft']['findings'] = summary_findings()
    citation = run['summary']['ai_draft']['findings'][0]['citations'][0]
    for text in ('Invented term.', ''):
        citation['quote'] = text
        checks = automatic_checks(run)
        assert citation in checks['invalid_references']
        assert checks['valid_references'] == checks['references'] - 1


def test_legacy_flat_summary_remains_one_evaluation_item():
    run = fixture()
    items = [item for item in review_items(run) if item['section'] == 'Deal summary']
    assert len(items) == 1
    assert items[0]['text'] == 'A short summary.'
    assert items[0]['declared_ids'] == ['rule']


def test_finding_keeps_its_own_sources():
    run = fixture()
    run['clauses'][0]['assessment']['cross_document_flags'] = [
        {'text': 'A separate observation.', 'citations': [{'evidence_id': 'wording', 'quote': 'Original term.'}]}]
    items = review_items(run)
    flag = next(item for item in items if 'cross_document_flags' in item['item_id'])
    assert flag['declared_ids'] == ['wording']
    assert flag['context_ids'] == []


def test_judge_corrects_unknown_ids_once(monkeypatch):
    run = fixture()
    calls = []

    def generate(**kwargs):
        calls.append(kwargs['payload'])
        return {'items': [{'item_id': item['item_id'], 'status': 'Supported', 'reason': 'Matches source.',
                           'evidence_ids': ['wrong'] if len(calls) == 1 else item['declared_ids']}
                          for item in kwargs['payload']['items']]}, {}

    monkeypatch.setattr('grounding.generate', lambda settings, **kwargs: generate(**kwargs))
    result = judge(None, Mock(), run)
    assert result['error'] is None
    assert len(calls) == 2
    assert calls[1]['validation_feedback']


def test_judge_limits_source_choices_to_sent_passages_and_keeps_item_validation(monkeypatch):
    run = fixture()
    run['clauses'][0]['assessment']['recommendation_reason'] = {
        'text': 'The proposal follows the standard term.',
        'citations': [{'evidence_id': 'rule', 'quote': 'Standard term.'}],
    }
    run['summary']['ai_draft']['evidence_ids'].append('missing-passage')
    feedback = []

    def generate(settings, *, payload, schema, **kwargs):
        allowed = schema['$defs']['Verdict']['properties']['evidence_ids']['items']['enum']
        assert allowed == [source['id'] for source in payload['sources']] == ['rule', 'wording']
        feedback.append(payload['validation_feedback'])
        return {'items': [
            {'item_id': item['item_id'], 'status': 'Supported', 'reason': 'Matches the source.',
             'evidence_ids': ['wording'] if len(feedback) == 1 and 'recommendation' in item else ['rule']}
            for item in payload['items']
        ]}, {}

    monkeypatch.setattr('grounding.generate', generate)
    result = judge(None, Mock(), run)
    assert not result['error'] and result['schema_hash']
    assert feedback == [[], ['Each verdict must refer only to that item’s declared or context passages.']]


def test_judge_can_return_empty_references_when_no_passages_are_available(monkeypatch):
    run = fixture()
    run['evidence'] = []

    def generate(settings, *, payload, schema, **kwargs):
        assert payload['sources'] == []
        assert schema['$defs']['Verdict']['properties']['evidence_ids']['maxItems'] == 0
        return {'items': [
            {'item_id': item['item_id'], 'status': 'Unclear', 'reason': 'Sources unavailable.', 'evidence_ids': []}
            for item in payload['items']
        ]}, {}

    monkeypatch.setattr('grounding.generate', generate)
    assert not judge(None, Mock(), run)['error']


def test_judge_does_not_loop_on_repeated_invalid_output(monkeypatch):
    mock = Mock(return_value=({'items': []}, {}))
    monkeypatch.setattr('grounding.generate', mock)
    result = judge(None, Mock(), fixture())
    assert result['error']
    assert not result['items']
    assert mock.call_count == 2


def test_comparison_includes_word_sources_and_supplied_tracker_entries():
    run = fixture()
    run['matter']['redlines'] = [{'redline_id': 'entry', 'clause_ref': '9',
        'original_text': 'Before.', 'proposed_text': 'After.'}]
    run['evidence'].append({'id': 'word-change', 'kind': 'docx', 'source_id': 'markup',
        'text': 'Changed wording.', 'source_name': 'Proposal.docx', 'locator': 'Clause 1'})
    run['amendments'][0].update(evidence_ids=['word-change'], tracker_ids=[],
                               discrepancies=['Change is absent from the supplied tracker.'])
    context = document_reconciliation(run)
    assert context['independent_word_changes_available']
    assert context['tracker_entries'] == run['matter']['redlines']
    assert context['actual_changes'][0]['word_evidence_ids'] == ['word-change']
    assert context['actual_changes'][0]['linked_tracker_ids'] == []
    assert set(context['source_ids']) == {'word-change', 'wording'}


def test_comparison_keeps_missing_sources_and_extraction_warnings_visible():
    run = fixture()
    run['issues'] = [{'source_id': 'markup', 'message': 'Unreadable revision.', 'blocking': True}]
    context = document_reconciliation(run)
    assert not context['independent_word_changes_available']
    assert not context['tracker_entries_available']
    assert context['extraction_warnings'] == run['issues']


def test_judge_receives_comparison_records_without_preset_results(monkeypatch):
    captured = []

    def generate(settings, **kwargs):
        payload = kwargs['payload']
        captured.append(payload)
        return {'items': [{'item_id': item['item_id'], 'status': 'Supported',
                           'reason': 'Supported by the supplied record.', 'evidence_ids': item['declared_ids']}
                          for item in payload['items']]}, {}

    monkeypatch.setattr('grounding.generate', generate)
    result = judge(None, Mock(), fixture())
    assert result['error'] is None
    assert 'document_reconciliation' in captured[0]
    assert 'expected_result' not in captured[0]['document_reconciliation']
    assert result['document_reconciliation'] == captured[0]['document_reconciliation']


def test_evaluator_only_preserves_reviews_and_does_not_generate_them(monkeypatch):
    review = fixture()
    report = {'matters': [{'matter_id': 'saved-review', 'run': review, 'seconds': 42,
                           'checks': {'coverage': True}, 'events': []}]}
    before = deepcopy(report['matters'][0])
    process = Mock(side_effect=AssertionError('Review generation must not run.'))
    evaluator = Mock(return_value={'items': [], 'calls': [], 'error': None})
    monkeypatch.setattr('run.process_run', process)
    monkeypatch.setattr('run.judge', evaluator)
    monkeypatch.setattr('run.save_report', Mock())
    reevaluate_saved(None, Mock(), report)
    assert report['matters'][0]['run'] == before['run']
    assert report['matters'][0]['seconds'] == before['seconds']
    assert report['matters'][0]['checks'] == before['checks']
    assert report['matters'][0]['events'] == before['events']
    assert report['evaluation_finished_at']
    process.assert_not_called()
    evaluator.assert_called_once()
