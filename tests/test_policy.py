"""Independent boundary checks against the actual policy source, not demo IDs."""
from pathlib import Path

import pytest

from backend.app.models import AssessmentOutput, Citation, CitedFinding, ClauseAssessment, Fact
from backend.app.policy import effective_volume, policy_catalog, reference_evidence, validate_assessment

ROOT = Path(__file__).resolve().parents[1]


def test_finding_quotes_are_checked_even_without_a_clause_level_copy():
    run, output = scenario()
    output.clauses[0].cross_document_flags = [CitedFinding(
        text='A supporting provision affects the recommendation.',
        citations=[Citation(evidence_id='source-random', quote='Words absent from the document.')],
    )]
    assert any('Quote does not match source source-random' in error
               for error in validate_assessment(output, run))


def scenario(policy_ref='PB-01', fallback_id='PB-01-B', tier=1, volume=500_000_000):
    policy = [e.model_dump() for e in reference_evidence(ROOT / 'playbook.md', 'policy')]
    selected = next(e for e in policy if policy_ref in e['locator'])
    amendment_evidence = {'id': 'source-random', 'source_id': 'different-filename',
        'kind': 'docx', 'text': 'Synthetic changed text.', 'source_name': 'renamed.docx',
        'locator': 'clause 15.2', 'source_hash': 'fixture'}
    run = {'matter': {'matter_id': 'NOT-IN-DATASET', 'merchant': {'risk_tier': tier},
                     'deal': {'estimated_annual_volume_eur': volume, 'order_form_status': 'Not yet issued'}},
           'evidence': policy + [amendment_evidence],
           'amendments': [{'id': 'amendment-random', 'evidence_ids': ['source-random']}]}
    assessment = ClauseAssessment(amendment_id='amendment-random', actual_change='Synthetic assessment fixture',
        materiality='high', classification='within_fallback', recommendation='accept',
        rationale='Source-linked policy condition test.', policy_refs=[policy_ref], fallback_id=fallback_id,
        citations=[Citation(evidence_id=selected['id'], quote=selected['text'].splitlines()[0]),
                   Citation(evidence_id='source-random', quote='Synthetic changed text.')])
    return run, AssessmentOutput(clauses=[assessment], cover_note_assessment='No cover note in fixture')


def test_catalog_uses_matrix_roles_without_accepting_header_as_role():
    evidence = [e.model_dump() for e in reference_evidence(ROOT / 'playbook.md', 'policy')]
    catalog = policy_catalog(evidence)
    assert set(catalog['roles']) == {'CC', 'HCL', 'GC', 'CR', 'FIN', 'HoP', 'HIS'}
    assert catalog['escalation_routes']['PB-06'] == ['CR', 'FIN']
    assert catalog['escalation_routes']['PB-01'] == ['GC']
    assert catalog['escalation_routes']['G9'] == ['HCL']


def test_general_rule_g2_authorises_mutual_confidentiality_only_in_its_clause():
    run, output = scenario()
    general_rules = next(item for item in run['evidence'] if item.get('locator') == 'General rules')
    rule = 'Making clause 13 mutual is `within_fallback` (CC).'
    wording = 'Each party shall keep confidential the information it receives from the other.'
    run['evidence'][-1]['text'] = wording
    run['amendments'][0]['clause_ref'] = '13.1'
    assessment = output.clauses[0]
    assessment.policy_refs = ['G2']
    assessment.fallback_id = 'G2'
    assessment.citations = [Citation(evidence_id=general_rules['id'], quote=rule),
                            Citation(evidence_id='source-random', quote=wording)]

    assert validate_assessment(output, run) == []
    run['amendments'][0]['clause_ref'] = '15.2'
    assert any('G2 only applies to clause 13' in error for error in validate_assessment(output, run))


def test_volume_boundary_uses_actual_metadata_not_matter_name():
    run, output = scenario(volume=500_000_000)
    assert validate_assessment(output, run) == []
    run['matter']['deal']['estimated_annual_volume_eur'] = 499_999_999
    assert any('authoritative volume' in e for e in validate_assessment(output, run))


@pytest.mark.parametrize('tier', [1, 2])
def test_either_tier_in_a_multi_tier_fallback_is_allowed(tier):
    run, output = scenario('PB-04', 'PB-04-A', tier=tier)
    assert validate_assessment(output, run) == []


def test_excluded_or_unknown_tier_cannot_be_accepted():
    run, output = scenario('PB-03', 'PB-03-A', tier=3)
    assert any('excludes this risk tier' in e for e in validate_assessment(output, run))
    run['matter']['merchant'].pop('risk_tier')
    assert any('known risk tier' in e for e in validate_assessment(output, run))


def test_committed_volume_overrides_forecast_and_must_come_from_source():
    run, output = scenario(volume=1_400_000_000)
    run['matter']['deal']['order_form_status'] = 'Initialled Order Form attached'
    source = {'id': 'form-page', 'kind': 'pdf', 'text': 'ORDER FORM. Committed Annual Volume EUR850,000,000. Forecast EUR1,400,000,000. Initialled HL/RM.'}
    run['evidence'].append(source)
    output.facts = [Fact(name='committed_annual_volume_eur', value='850000000',
                         citations=[Citation(evidence_id='form-page', quote='Committed Annual Volume EUR850,000,000.')])]
    by_id = {e['id']:e for e in run['evidence']}
    assert effective_volume(run['matter'], output, by_id) == 850_000_000
    output.facts[0].citations[0].evidence_id = 'source-random'
    assert effective_volume(run['matter'], output, by_id) is None


def test_declared_order_form_with_no_cited_volume_does_not_use_sales_estimate():
    run, output = scenario(volume=1_400_000_000)
    run['matter']['deal']['order_form_status'] = 'Order Form exists'
    assert any('authoritative volume' in e for e in validate_assessment(output, run))


def test_specialist_fallback_cannot_be_accepted_by_counsel():
    run, output = scenario('PB-06', 'PB-06-B', volume=1_000_000_000)
    assert any('specialist sign-off' in e for e in validate_assessment(output, run))
    output.clauses[0].recommendation = 'escalate'
    output.clauses[0].approval_roles = ['CR']
    assert any('every sign-off' in e for e in validate_assessment(output, run))
    output.clauses[0].approval_roles = ['CR','FIN']
    assert validate_assessment(output, run) == []


def test_wrong_escalation_role_is_rejected_even_when_role_exists_in_matrix():
    run, output = scenario()
    clause = output.clauses[0]
    clause.classification = 'outside_playbook'
    clause.recommendation = 'escalate'
    clause.fallback_id = None
    clause.approval_roles = ['HIS']
    assert any('policy route' in e for e in validate_assessment(output, run))
    clause.approval_roles = ['GC']
    assert validate_assessment(output, run) == []


def test_escalation_cannot_borrow_authority_from_an_unrelated_fallback():
    run, output = scenario()
    clause = output.clauses[0]
    clause.classification = 'outside_playbook'
    clause.recommendation = 'escalate'
    clause.fallback_id = 'PB-06-B'
    clause.approval_roles = ['CR', 'FIN']
    assert any('fallback must match' in error for error in validate_assessment(output, run))
    clause.fallback_id = 'PB-99-X'
    assert any('unknown fallback' in error for error in validate_assessment(output, run))


def test_identified_hard_line_cannot_be_accepted_or_escalated_for_waiver():
    run, output = scenario()
    clause = output.clauses[0]
    clause.classification = 'non_negotiable'
    clause.hard_line = True
    assert any('hard lines' in e for e in validate_assessment(output, run))
    clause.recommendation = 'escalate'
    clause.approval_roles = ['GC']
    assert any('hard lines' in e for e in validate_assessment(output, run))
    clause.recommendation = 'counter'
    clause.counter_language = 'Revert to the standard position.'
    clause.approval_roles = []
    assert validate_assessment(output, run) == []


def test_missing_classification_or_failed_condition_cannot_be_accepted():
    run, output = scenario()
    output.clauses[0].classification = None
    assert any('undetermined' in e or 'established' in e for e in validate_assessment(output, run))
    output.clauses[0].classification = 'within_fallback'
    output.clauses[0].uncertainty = ['Cannot establish applicable volume.']
    assert any('unresolved facts' in e for e in validate_assessment(output, run))


@pytest.mark.parametrize('quote', ['Invented statement.', '   '])
def test_fabricated_or_blank_quotation_is_rejected(quote):
    run, output = scenario()
    output.clauses[0].citations[-1].quote = quote
    assert any('Quote does not match' in e for e in validate_assessment(output, run))


def test_another_clause_cannot_satisfy_amendment_citation_requirement():
    run, output = scenario()
    run['evidence'].append({'id':'other-clause', 'kind':'docx', 'text':'Other amendment.'})
    output.clauses[0].citations[-1] = Citation(evidence_id='other-clause', quote='Other amendment.')
    assert any('belonging to this amendment' in e for e in validate_assessment(output, run))


def test_prior_concession_requires_supporting_evidence_not_only_current_markup():
    from backend.app.models import Condition
    run, output = scenario('PB-03','G4',tier=2)
    output.clauses[0].conditions = [Condition(description='Same group, live agreement, same or narrower scope.',
                                            met=True,evidence_ids=['source-random'])]
    assert any('prior concession needs' in e for e in validate_assessment(output,run))
    run['evidence'].append({'id':'prior-scan', 'kind':'pdf_scanned',
                            'text':'Signed prior agreement and side letter.', 'source_id':'prior'})
    output.clauses[0].citations.append(Citation(evidence_id='prior-scan',quote='Signed prior agreement and side letter.'))
    assert validate_assessment(output,run) == []


def test_explicit_condition_result_requires_factual_source_reference():
    from backend.app.models import Condition
    run,output = scenario()
    output.clauses[0].conditions = [Condition(description='Risk tier is eligible.',met=True)]
    assert any('factual basis' in e for e in validate_assessment(output,run))


@pytest.mark.parametrize('policy_ref,fallback_id',[('PB-02','PB-02-2'),('PB-05','PB-05-B')])
def test_selected_specialist_fallback_routes_to_its_named_role(policy_ref,fallback_id):
    run,output = scenario(policy_ref,fallback_id,tier=2)
    output.clauses[0].recommendation='escalate'
    output.clauses[0].approval_roles=['HCL']
    assert validate_assessment(output,run) == []


def committed_volume_scenario(text, value, quote=None):
    run, output = scenario(volume=1_400_000_000)
    run['matter']['deal']['order_form_status'] = 'Initialled Order Form attached'
    run['evidence'].append({'id': 'order-form', 'kind': 'pdf', 'text': text})
    output.facts = [Fact(name='committed_annual_volume_eur', value=value,
        citations=[Citation(evidence_id='order-form', quote=quote or text)])]
    return run, output


def test_forecast_beside_commitment_cannot_establish_fallback_eligibility():
    text = 'Committed Annual Volume EUR85,000,000. Forecast EUR1,400,000,000.'
    run, output = committed_volume_scenario(text, '1400000000')
    assert effective_volume(run['matter'], output, {e['id']: e for e in run['evidence']}) is None
    assert any('authoritative volume' in error for error in validate_assessment(output, run))


@pytest.mark.parametrize('text', [
    '| Committed Annual Volume | €850,000,000 (minimum annual volume commitment; shortfall fee applies) |',
    'Committed Annual Volume: EUR 850,000,000. Forecast EUR1,400,000,000.',
    'Committed Annual Volume €850m; forecast €1.4bn.',
    'Committed Annual Volume (EUR): 850000000.',
])
def test_source_labelled_commitment_remains_eligible(text):
    run, output = committed_volume_scenario(text, '850000000')
    assert effective_volume(run['matter'], output, {e['id']: e for e in run['evidence']}) == 850_000_000
    assert validate_assessment(output, run) == []


@pytest.mark.parametrize('text,quote', [
    ('Committed Annual Volume EUR850,000,000. Committed Annual Volume EUR85,000,000.', 'Committed Annual Volume EUR850,000,000.'),
    ('Committed Annual Volume EUR850,000,000. Forecast EUR850,000,000.', 'Forecast EUR850,000,000.'),
    ('Committed Annual Volume USD850,000,000.', None),
])
def test_ambiguous_or_unlabelled_commitment_evidence_remains_unknown(text, quote):
    run, output = committed_volume_scenario(text, '850000000', quote)
    assert effective_volume(run['matter'], output, {e['id']: e for e in run['evidence']}) is None


def test_uncited_pdf_paragraph_on_the_same_page_can_disqualify_a_commitment():
    run, output = committed_volume_scenario('Committed Annual Volume EUR850,000,000.', '850000000')
    run['evidence'][-1].update(source_id='pdf-order-form', page=1)
    uncited = {'id': 'conflict', 'source_id': 'pdf-order-form', 'kind': 'pdf', 'page': 1,
               'text': 'Committed Annual Volume EUR85,000,000.'}

    errors = validate_assessment(output, run, source_evidence=[*run['evidence'], uncited])
    assert any('authoritative volume' in error for error in errors)


def test_supplied_cover_note_requires_assessment_and_its_own_citation():
    run, output = scenario()
    run['matter']['cover_note'] = 'Only drafting clarifications.'
    run['evidence'].append({'id': 'merchant-note', 'source_id': 'cover_note',
                            'kind': 'context', 'text': run['matter']['cover_note']})
    output.cover_note_assessment = '   '
    assert any('Provide an assessment' in e for e in validate_assessment(output, run))
    output.cover_note_assessment = 'The note understates the liability change.'
    output.cover_note_citations = [output.clauses[0].citations[0]]
    assert any('Cite the supplied merchant cover note' in e for e in validate_assessment(output, run))
    output.cover_note_citations = [Citation(evidence_id='merchant-note', quote='Only drafting clarifications.')]
    assert validate_assessment(output, run) == []


@pytest.mark.parametrize('field', ['actual_change', 'rationale'])
def test_clause_explanation_cannot_be_blank(field):
    run, output = scenario()
    setattr(output.clauses[0], field, '   ')
    assert validate_assessment(output, run)
