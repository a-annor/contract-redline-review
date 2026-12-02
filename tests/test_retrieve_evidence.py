"""Retrieval checks against independent contract fixtures."""
from pathlib import Path

import numpy as np
import pytest

from backend.app import embeddings, model_client
from backend.app.config import Settings
from backend.app.models import Amendment, Evidence, MatterInput
from backend.app.policy import policy_catalog, reference_evidence
from backend.app.skills import retrieve_evidence
from backend.app.skills.matter_assessment import AssessmentInput, assess_matter
from tests import assessment_response


ROOT = Path(__file__).resolve().parents[1]


def source(evidence_id, source_id, kind, locator, text, *, page=None):
    return Evidence(id=evidence_id, source_id=source_id, source_name='Uploaded source',
                    kind=kind, locator=locator, text=text, page=page).model_dump()


def contract_context(amendment, passages):
    standard = reference_evidence(ROOT / 'msa_standard.md', 'baseline')
    playbook = reference_evidence(ROOT / 'playbook.md', 'policy')
    proposed = source('markup-change', 'markup', 'docx', f'Clause {amendment.clause_ref}',
                      amendment.proposed_text)
    return {
        'matter': MatterInput(matter_id='example', merchant={}, deal={}).model_dump(),
        'amendments': [amendment.model_dump()],
        'evidence': [proposed, *passages, *(item.model_dump() for item in standard + playbook)],
    }


def test_changed_definition_keeps_related_standard_terms_and_policy(tmp_path):
    context = contract_context(Amendment(
        id='amendment', clause_ref='1.5', evidence_ids=['markup-change'],
        original_text='“Losses” means Chargebacks and Fines.',
        proposed_text='“Losses” means charges other than those defined in clause 6.',
    ), [])

    selected, mode = retrieve_evidence.select_evidence(context, tmp_path)

    assert mode == 'references and document context'
    assert 'markup-change' in {item['id'] for item in selected}
    assert {'6', '14', '15'} <= {
        item['locator'].split('.', 1)[0] for item in selected if item['kind'] == 'baseline'
    }
    policy = policy_catalog(selected)
    assert {'G3', 'PB-01', 'PB-02', 'PB-08'} <= policy['rules'].keys()
    assert {'PB-06', 'PB-13'}.isdisjoint(policy['rules'])
    assert 'GC' in policy['roles']


def test_merchant_precedence_keeps_material_pages_and_secondary_policy(tmp_path):
    section_topics = {
        2: 'Authorisation is required for disclosures to payment networks.',
        3: 'The supplier must permit on-site audits.',
        4: 'The supplier must indemnify the merchant without a limit on liability.',
    }
    pages = [source(f'paper-{page}', 'merchant-paper', 'pdf', f'Page {page}',
                    section_topics.get(page, 'Signed addendum.') + ' Standard appendix.' * 100,
                    page=page) for page in range(1, 8)]
    context = contract_context(Amendment(
        id='amendment', clause_ref='11.2', evidence_ids=['markup-change'],
        original_text='Schedule 3 applies to optional services.',
        proposed_text='The attached merchant addendum applies and prevails over every term of this agreement.',
    ), pages)

    selected, _ = retrieve_evidence.select_evidence(context, tmp_path)

    assert {'paper-2', 'paper-3', 'paper-4'} <= {item['id'] for item in selected}
    assert {'G6', 'PB-01', 'PB-02', 'PB-09', 'PB-10'} <= policy_catalog(selected)['rules'].keys()


@pytest.mark.parametrize('with_embeddings', [True, False])
def test_long_pdf_selects_the_matching_paragraph_and_nearby_context(tmp_path, monkeypatch, with_embeddings):
    blocks = [
        ('intro', 1, 'Agreement between the named parties.'),
        ('date', 1, 'Effective from 1 January.'),
        ('unrelated', 2, 'Administrative information. ' * 250),
        ('heading', 2, 'Exit conditions'),
        ('match', 2, 'Either party may end the agreement with one month’s notice.'),
        ('condition', 2, 'This applies after the initial term.'),
        ('other', 2, 'The data controller retains its obligations.'),
        ('signature', 3, 'Signed on behalf of the named parties.'),
    ]
    context = contract_context(Amendment(
        id='amendment', clause_ref='17.1', evidence_ids=['markup-change'],
        original_text='Termination is subject to a notice period.', proposed_text='Give thirty days’ notice.',
    ), [source(key, 'prior', 'pdf_scanned', f'page {page}', text, page=page) for key, page, text in blocks])
    def similarity(queries, passages, _state_dir):
        if with_embeddings:
            return [{key: float(key == 'match') for key in passages} for _ in queries]
        return None

    monkeypatch.setattr(retrieve_evidence, 'similarity_scores', similarity)

    selected, _ = retrieve_evidence.select_evidence(context, tmp_path)
    passages = [item for item in selected if item['source_id'] == 'prior']
    expected = ['intro', 'date', 'heading', 'match', 'condition', 'signature'] if with_embeddings else ['intro', 'date', 'signature']
    assert [item['id'] for item in passages] == expected
    if with_embeddings:
        assert next(item for item in passages if item['id'] == 'match')['locator'] == 'page 2'


def test_batch_groups_keep_definition_dependencies_and_shared_policy_positions():
    definition = Amendment(id='definition', clause_ref='1.5', original_text='“Losses” means Chargebacks and Fines.',
                           proposed_text='“Losses” means charges other than those under clause 6.')
    context = contract_context(definition, [])
    context['amendments'].extend(Amendment(id=key, clause_ref=ref, original_text='Original wording.',
                                           proposed_text='Proposed wording.').model_dump()
                                 for key, ref in [('term','16.1'), ('cap','15.2'),
                                                  ('jurisdiction','20.1'), ('exit','17.1')])
    groups = {frozenset(group) for group in retrieve_evidence.amendment_groups(context)}
    assert groups == {frozenset({'definition', 'cap'}), frozenset({'term', 'exit'}),
                      frozenset({'jurisdiction'})}


def test_semantic_support_selection_survives_renaming_and_reordering(tmp_path, monkeypatch):
    pages = [source(f'prior-{page}', 'prior-contract', 'pdf', f'Page {page}',
                    'Unrelated administrative detail. ' * 100, page=page) for page in range(1, 13)]
    pages[1]['text'] = 'Funds become available no later than the following banking day. ' + pages[1]['text']
    context = contract_context(Amendment(
        id='amendment', clause_ref='4.1', evidence_ids=['markup-change'],
        original_text='Settlement is T+3.', proposed_text='Settlement is T+1.',
    ), pages)

    def similarity(queries, passages, _state_dir):
        return [{key: float(key == 'prior-2') for key in passages} for _ in queries]

    monkeypatch.setattr(retrieve_evidence, 'similarity_scores', similarity)
    selected, mode = retrieve_evidence.select_evidence(context, tmp_path)
    assert 'local embeddings' in mode
    ids = {item['id'] for item in selected}
    assert 'prior-2' in ids
    assert 'prior-8' not in ids

    renamed = [{**item, 'source_name': 'New filename'} for item in reversed(context['evidence'])]
    reordered, _ = retrieve_evidence.select_evidence({**context, 'evidence': renamed}, tmp_path)
    assert {item['id'] for item in reordered} == ids


def test_assessment_checks_quotes_against_selected_source_ids(tmp_path, monkeypatch):
    duplicate_quote = 'Settlement will use funds already received.'
    context = contract_context(Amendment(
        id='amendment', clause_ref='4.1', evidence_ids=['markup-change'],
        original_text='Settlement shall use funds already received.', proposed_text=duplicate_quote,
    ), [source('unused-tracker', 'tracker', 'tracker', 'Tracker clause 4.1', duplicate_quote)])
    general_rules = next(item for item in context['evidence'] if item['locator'] == 'General rules')
    assessment = {
        'amendment_id': 'amendment', 'actual_change': 'Changes shall to will.',
        'classification': 'within_standard', 'recommendation': 'accept',
        'recommendation_reason': {'text': 'The settlement obligation stays the same.',
                                  'citations': [{'evidence_id': 'markup-change'}]},
        'rationale': 'The obligation is unchanged.', 'policy_refs': ['G1'],
        'citations': [{'evidence_id': 'markup-change', 'quote': duplicate_quote},
                      {'evidence_id': general_rules['id'], 'quote': 'G1'}],
    }
    observed = {}

    def generate(*args, payload, **kwargs):
        observed.update(payload)
        return assessment_response([assessment]), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    configured = Settings(root=tmp_path)
    inputs = AssessmentInput.model_validate({**context, 'current_date': '2026-11-04'})

    assert assess_matter(configured, inputs).errors == []
    assert all(item['kind'] != 'tracker' for item in observed['evidence'])
    amendment, = observed['actual_amendments']
    assert amendment['original_text'] == 'Settlement shall use funds already received.'
    assert amendment['proposed_evidence_ids'] == [observed['evidence'][0]['id']]
    assert 'proposed_text' not in amendment
    assert all('source_name' not in item for item in observed['evidence'])
    assert observed['source_names']['markup'] == 'Uploaded source'

    assessment['citations'][0]['quote'] = 'Settlement will be immediate.'
    materialized = assess_matter(configured, inputs)
    assert materialized.errors == []
    citation = materialized.output.clauses[0].citations[0]
    assert citation.quote == next(e.text for e in inputs.evidence if e.id == citation.evidence_id)
    assessment['citations'][0] = {'evidence_id': 'unused-tracker', 'quote': duplicate_quote}
    assert 'Unknown or unreadable evidence ID unused-tracker' in ' '.join(assess_matter(configured, inputs).errors)


def test_assessment_reuses_both_word_versions_and_citable_deal_facts(tmp_path, monkeypatch):
    amendment = Amendment(id='amendment', clause_ref='4.1', original_text='Settled in three days.\nAfter acceptance.',
                          proposed_text='', evidence_ids=['first', 'second'])
    context = contract_context(amendment, [
        source('first', 'markup', 'docx', 'Clause 4.1, original', '4.1 Settled in three days.'),
        source('second', 'markup', 'docx', 'Clause 4.1, original', 'After acceptance.'),
        source('merchant', 'metadata', 'metadata', 'merchant.legal_name', 'Example name'),
        source('conflict', 'metadata', 'metadata', 'merchant.legal_name', 'Different source value'),
    ])
    context['matter']['merchant']['legal_name'] = 'Example name'
    observed = {}

    def generate(*args, payload, **kwargs):
        observed.update(payload)
        return {'clauses': {'amendment': {
            'actual_change': 'The proposed version deletes the wording.', 'classification': None,
            'recommendation': None, 'rationale': 'The supplied wording was removed.',
            'rationale_citations': [{'evidence_id': 'first'}],
        }}, 'facts': [{'name': 'merchant_name', 'value': 'Example name',
                       'citations': [{'evidence_id': 'merchant'}]}]}, {}

    monkeypatch.setattr(model_client, 'generate', generate)
    result = assess_matter(Settings(root=tmp_path), AssessmentInput.model_validate(
        {**context, 'current_date': '2026-11-04'}))
    outgoing, = observed['actual_amendments']
    assert outgoing['original_evidence_ids'] == [item['id'] for item in observed['evidence']
                                                 if item['locator'] == 'Clause 4.1, original']
    assert 'original_text' not in outgoing
    assert outgoing['proposed_text'] == ''
    passages = [item for item in observed['evidence'] if item['locator'] == 'merchant.legal_name']
    assert 'text' not in passages[0]
    assert passages[1]['text'] == 'Different source value'
    assert result.output.facts[0].citations[0].quote == 'Example name'


def test_assessment_resolves_short_ids_and_keeps_cover_note_as_context(tmp_path, monkeypatch):
    note = source('note', 'cover_note', 'context', 'cover_note', 'Requested a smaller fee.')
    amendment = Amendment(id='price', clause_ref='5.2', original_text='The fee shall apply.',
                          proposed_text='The fee will apply.', evidence_ids=['markup-change'])
    context = contract_context(amendment, [note])
    context['matter']['cover_note'] = note['text']

    def generate(*args, payload, **kwargs):
        amendment_id = payload['actual_amendments'][0]['evidence_ids'][0]
        assert any(item.get('text') == note['text'] for item in payload['evidence'])
        return assessment_response([{
            'amendment_id': 'price', 'actual_change': 'Changes shall to will.',
            'classification': 'within_standard', 'recommendation': 'accept',
            'recommendation_reason': {'text': 'The fee obligation stays the same.',
                                      'citations': [{'evidence_id': amendment_id}]},
            'rationale': 'The obligation remains the same.', 'policy_refs': ['G1'],
            'citations': [{'evidence_id': amendment_id}],
            'conditions': [{'description': 'The wording is present.', 'met': True,
                            'evidence_ids': [amendment_id]}],
        }]), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    inputs = AssessmentInput.model_validate({**context, 'current_date': '2026-11-04'})
    result = assess_matter(Settings(root=tmp_path), inputs)
    assert not result.errors
    clause, = result.output.clauses
    assert clause.conditions[0].evidence_ids == ['markup-change']
    assert clause.citations[0].evidence_id == 'markup-change'
    assert 'G1' in clause.citations[1].quote
    assert set(result.output.model_dump()) == {'clauses', 'facts'}


@pytest.mark.parametrize('clause_ref, expected', [('13.1', 'G2'), ('15.2', None)])
def test_only_matching_scoped_rule_resolves_omitted_fallback(tmp_path, monkeypatch, clause_ref, expected):
    amendment = Amendment(id='amendment', clause_ref=clause_ref, original_text='One party is bound.',
                          proposed_text='Both parties are bound.', evidence_ids=['markup-change'])
    context = contract_context(amendment, [])
    def generate(*args, payload, **kwargs):
        return assessment_response([{
            'amendment_id': 'amendment', 'actual_change': 'Makes the term mutual.',
            'classification': 'within_fallback', 'recommendation': 'accept',
            'recommendation_reason': {
                'text': 'The proposed confidentiality obligation is mutual.',
                'citations': [{'evidence_id': payload['actual_amendments'][0]['evidence_ids'][0]}],
            },
            'rationale': 'G2 permits mutual confidentiality.', 'policy_refs': ['G2'],
            'citations': [{'evidence_id': payload['actual_amendments'][0]['evidence_ids'][0]}],
        }]), {}

    monkeypatch.setattr(model_client, 'generate', generate)
    inputs = AssessmentInput.model_validate({**context, 'current_date': '2026-11-04'})
    result = assess_matter(Settings(root=tmp_path), inputs)
    assert result.output.clauses[0].fallback_id == expected
    assert bool(result.errors) == (expected is None)


def test_unchanged_passage_reuses_local_vector(tmp_path, monkeypatch):
    encoded = []

    def encode(texts, *_):
        encoded.extend(texts)
        return np.array([[1.0, 0.0] for _ in texts], dtype=np.float32)

    monkeypatch.setattr(embeddings, '_encoder', lambda _: (None, None))
    monkeypatch.setattr(embeddings, '_encode', encode)
    passage = 'Funds become available on the next banking day.'
    query = 'Settlement timing.'
    assert embeddings.similarity_scores([query], {'one': passage}, tmp_path) == [{'one': 1.0}]
    assert embeddings.similarity_scores([query], {'renamed': passage}, tmp_path) == [{'renamed': 1.0}]
    assert encoded.count(passage) == 1
