"""Inconclusive reviews allow bounded counsel decisions through the normal API."""
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.store import Store
from tests.test_workflow import ready_run

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def review_api(tmp_path, monkeypatch):
    for name in ['playbook.md', 'msa_standard.md']:
        (tmp_path / name).write_bytes((ROOT / name).read_bytes())
    monkeypatch.setattr('backend.app.model_client.generate',
                        lambda *a, **kw: pytest.fail('Counsel decisions must not call a model'))
    app = create_app(Settings(root=tmp_path, state_dir=tmp_path / 'state', input_root=tmp_path))
    run = ready_run(app.state.store)
    app.state.store.save(run)
    with TestClient(app) as client:
        yield client, app, run


def action(run, **values):
    return {'expected_version': run['version'], 'actor_id': 'counsel-demo', **values}


def inconclusive(app, run, *, policy_ref=None, hard_line=False):
    clause = run['clauses'][0]
    clause['assessment'].update(recommendation=None, uncertainty=['A material point remains unresolved.'])
    if policy_ref:
        source = next(entry for entry in run['evidence'] if entry['kind'] == 'policy' and policy_ref in entry['text'])
        clause['assessment']['policy_refs'] = [policy_ref]
        clause['assessment']['citations'].append({'evidence_id': source['id'], 'quote': source['text']})
    if hard_line:
        clause['assessment'].update(classification='non_negotiable', hard_line=True)
    clause['original_assessment'] = deepcopy(clause['assessment'])
    app.state.store.save(run)
    return run


def patch(client, run, **values):
    return client.patch(f'/api/runs/{run["id"]}/clauses/new-amendment', json=action(run, **{
        'recommendation': 'counter', 'rationale': 'Counsel requires revised wording before proceeding.', **values,
    }))


def open_documents(client, run):
    from backend.app.document_review import document_key
    seen = set()
    for entry in run['evidence']:
        if document_key(entry) in seen:
            continue
        seen.add(document_key(entry))
        response = client.post(f'/api/runs/{run["id"]}/evidence/{entry["id"]}/view',
                               json=action(run, whole_document=True))
        assert response.status_code == 200, response.text
        run = response.json()
    return run


def complete(client, run):
    text = 'Counsel requires negotiation. Revised terms are needed before this review can support signing.'
    summary = client.put(f'/api/runs/{run["id"]}/summary', json=action(run, text=text, next_step='negotiate'))
    assert summary.status_code == 200, summary.text
    run = summary.json()
    saved = client.post(f'/api/runs/{run["id"]}/complete', json=action(
        run, action='negotiate', expected_summary_text=text, submit_escalation=False))
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_failed_review_opens_as_pending_without_adopting_ai_output(review_api):
    client, app, run = review_api
    original_ai = deepcopy(run['clauses'][0]['original_assessment'])
    run['facts'] = [{'name': 'recorded_context', 'value': 'Retain this supplied context.', 'citations': []}]
    original_facts = deepcopy(run['facts'])
    run.update(status='failed', error='AI processing interrupted.', validation_errors=['Unusable response.'])
    app.state.store.save(run)

    response = client.post(f'/api/runs/{run["id"]}/manual-review', json=action(run))

    assert response.status_code == 200, response.text
    opened = response.json()
    assert opened['status'] == 'ready' and opened['manual_review']
    assert opened['facts'] == original_facts
    clause = opened['clauses'][0]
    assert clause['assessment']['recommendation'] is None and not clause['confirmed']
    assert clause['assessment']['classification'] is None and clause['assessment']['uncertainty']
    assert clause['previous_assessment'] == original_ai
    assert clause['previous_assessment_verified'] is True
    assert opened['manual_failure']['validation_errors'] == ['Unusable response.']
    assert opened['ai_recommendation'] is None and not opened['can_complete']

    opened = open_documents(client, opened)
    decision = patch(client, opened)
    assert decision.status_code == 200, decision.text
    saved = complete(client, decision.json())
    assert saved['review_complete'] and saved['next_step'] == 'negotiate'
    assert saved['clauses'][0]['assessment']['classification'] is None
    assert saved['clauses'][0]['assessment']['uncertainty']
    assert saved['facts'] == original_facts
    assert Store(app.state.store.path).get(saved['id'])['reviewed']


@pytest.mark.parametrize('status', ['assessing', 'ready'])
def test_manual_entry_cannot_replace_processing_or_available_review(review_api, status):
    client, app, run = review_api
    run['status'] = status
    app.state.store.save(run)
    response = client.post(f'/api/runs/{run["id"]}/manual-review', json=action(run))
    assert response.status_code == 409
    assert not app.state.store.get(run['id']).get('manual_review')


def test_manual_entry_needs_extracted_amendments(review_api):
    client, app, run = review_api
    run.update(status='failed', clauses=[], amendments=[])
    app.state.store.save(run)
    response = client.post(f'/api/runs/{run["id"]}/manual-review', json=action(run))
    assert response.status_code == 409


@pytest.mark.parametrize('actor', ['gc-demo', 'unknown'])
def test_only_counsel_can_open_failed_review(review_api, actor):
    client, app, run = review_api
    run['status'] = 'failed'
    app.state.store.save(run)
    response = client.post(f'/api/runs/{run["id"]}/manual-review', json=action(run, actor_id=actor))
    assert response.status_code == 409


def test_inconclusive_decision_requires_opened_documents(review_api):
    client, app, run = review_api
    run = inconclusive(app, run)
    response = patch(client, run)
    assert response.status_code == 409 and 'Open the required documents' in response.json()['detail']
    stored = app.state.store.get(run['id'])
    assert stored['version'] == run['version'] and not stored['clauses'][0]['confirmed']


@pytest.mark.parametrize('comment', ['', '   '])
def test_inconclusive_decision_requires_a_comment(review_api, comment):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    response = patch(client, run, rationale=comment)
    assert response.status_code == 422
    assert not app.state.store.get(run['id'])['clauses'][0]['confirmed']


def test_accept_is_unavailable_even_after_evidence_review(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    response = patch(client, run, recommendation='accept')
    assert response.status_code == 409 and 'cannot be accepted' in response.json()['detail']
    assert app.state.store.get(run['id'])['clauses'][0]['assessment']['recommendation'] is None


@pytest.mark.parametrize('decision', ['counter', 'reject'])
def test_counsel_decision_confirms_without_rewriting_the_ai_assessment(review_api, decision):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    original = deepcopy(run['clauses'][0]['original_assessment'])
    facts = deepcopy(run['facts'])
    response = patch(client, run, recommendation=decision)
    assert response.status_code == 200, response.text
    changed = response.json()
    clause = changed['clauses'][0]
    assert clause['confirmed'] and clause['counsel_comment']
    assert clause['assessment']['recommendation'] == decision
    assert clause['assessment']['classification'] == original['classification']
    assert clause['assessment']['uncertainty'] == original['uncertainty']
    assert clause['original_assessment'] == original and changed['facts'] == facts
    saved = complete(client, changed)
    assert saved['review_complete'] and saved['next_step'] == 'negotiate'
    restored = Store(app.state.store.path).get(saved['id'])
    assert restored['reviewed'] and restored['clauses'][0]['original_assessment'] == original


def test_inconclusive_confirmation_cannot_skip_the_decision(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    response = client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm', json=action(run))
    assert response.status_code == 409 and 'decision and comment' in response.json()['detail']


def test_inconclusive_patch_rejects_stale_version_and_wrong_role(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    assert patch(client, run, actor_id='gc-demo').status_code == 409
    assert patch(client, run, expected_version=run['version'] - 1).status_code == 409
    assert not app.state.store.get(run['id'])['clauses'][0]['confirmed']


def test_inconclusive_hard_line_cannot_be_escalated(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run, policy_ref='PB-01', hard_line=True))
    response = patch(client, run, recommendation='escalate')
    assert response.status_code == 409 and 'non-negotiable' in response.json()['detail']


def test_inconclusive_escalation_uses_the_cited_approval_route(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run, policy_ref='PB-01'))
    response = patch(client, run, recommendation='escalate')
    assert response.status_code == 200, response.text
    clause = response.json()['clauses'][0]
    assert clause['confirmed'] and clause['assessment']['approval_roles'] == ['GC']
    assert response.json()['next_step'] == 'escalate'


@pytest.mark.parametrize('roles', [[], ['GC']])
def test_inconclusive_escalation_cannot_invent_a_route(review_api, roles):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    response = patch(client, run, recommendation='escalate', approval_roles=roles)
    assert response.status_code == 409
    assert not app.state.store.get(run['id'])['clauses'][0]['confirmed']


def test_ordinary_ai_override_still_needs_separate_confirmation(review_api):
    client, _, run = review_api
    original = deepcopy(run['clauses'][0]['original_assessment'])
    response = patch(client, run)
    assert response.status_code == 200, response.text
    changed = response.json()
    assert not changed['clauses'][0]['confirmed']
    assert changed['clauses'][0]['original_assessment'] == original
    blocked = client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm', json=action(changed))
    assert blocked.status_code == 409
    opened = open_documents(client, changed)
    confirmed = client.post(f'/api/runs/{run["id"]}/clauses/new-amendment/confirm', json=action(opened))
    assert confirmed.status_code == 200 and confirmed.json()['clauses'][0]['confirmed']


def test_counsel_decision_cannot_edit_classification_or_shared_facts(review_api):
    client, app, run = review_api
    run = open_documents(client, inconclusive(app, run))
    before_classification = run['clauses'][0]['assessment']['classification']
    facts = deepcopy(run['facts'])
    response = patch(client, run, classification='non_negotiable', committed_annual_volume_eur=123)
    assert response.status_code == 200, response.text
    assert response.json()['clauses'][0]['assessment']['classification'] == before_classification
    assert response.json()['facts'] == facts
