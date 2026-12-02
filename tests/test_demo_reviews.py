"""Recorded examples seed a fresh database and leave local work intact."""
from copy import deepcopy
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.models import AssessmentOutput, MatterInput
from backend.app.store import Store

ROOT = Path(__file__).resolve().parents[1]


def test_first_start_imports_records_and_history_once(tmp_path):
    source = Store(tmp_path / 'source.sqlite3')
    run = source.create_run('Recorded example', {'matter_id': 'example', 'merchant': {}, 'deal': {}})
    run.update(status='ready', stage='Ready for user review')
    source.save(run)
    record = {'run': deepcopy(run), 'events': source.events(run['id'])}
    (tmp_path / 'demo').mkdir()
    snapshot = tmp_path / 'demo/reviews.json'
    snapshot.write_text(json.dumps([record]))
    settings = Settings(root=tmp_path, state_dir=tmp_path / 'local')

    app = create_app(settings)
    saved = app.state.store.get(run['id'])
    assert saved['updated_at'] == record['run']['updated_at']
    assert app.state.store.events(run['id']) == record['events']
    saved['title'] = 'Local edit'
    app.state.store.save(saved)
    app.state.store.create_run('New local review', {'matter_id': 'new', 'merchant': {}, 'deal': {}})

    restarted = create_app(settings)
    assert restarted.state.store.get(run['id'])['title'] == 'Local edit'
    assert len(restarted.state.store.list()) == 2
    assert json.loads(snapshot.read_text()) == [record]


def test_supplied_demo_opens_without_model_calls_or_local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr('backend.app.model_client.generate', lambda *a, **kw: (_ for _ in ()).throw(
        AssertionError('Viewing a saved review must not call the model.')))
    settings = Settings(root=ROOT, state_dir=tmp_path)
    recorded = {entry['run']['id']: entry['run'] for entry in json.loads((ROOT / 'demo/reviews.json').read_text())}
    app = create_app(settings)
    with TestClient(app) as client:
        runs = client.get('/api/runs').json()
        assert len(runs) == 8
        for row in runs:
            response = client.get(f'/api/runs/{row["id"]}')
            assert response.status_code == 200
            run = response.json()
            assert run['status'] == 'ready' and run['clauses'] and run['summary']['text']
            assert isinstance(run['document_progress']['opened'], int)
            assert isinstance(run['document_progress']['total'], int)
            assert isinstance(run['review_blockers'], list)
            evidence = {entry['id']: entry for entry in run['evidence']}
            AssessmentOutput.model_validate({
                'clauses': [clause['assessment'] for clause in run['clauses']], 'facts': run['facts'],
            })
            for clause in run['clauses']:
                assert isinstance(clause['inconclusive'], bool)
                assert isinstance(clause['can_escalate_inconclusive'], bool)
                assert set(clause['required_evidence_ids']) <= evidence.keys()
                for assessment in (clause['assessment'], clause['original_assessment']):
                    reason = assessment['recommendation_reason']
                    assert 0 < len(reason['text']) <= 240 and len(reason['text'].splitlines()) == 1
                    cited = {reference['evidence_id'] for reference in reason['citations']}
                    assert 1 <= len(cited) <= 4
                    assert cited <= {reference['evidence_id'] for reference in assessment['citations']}
            for citation in source_citations({
                'clauses': run['clauses'], 'summary': run['summary'], 'facts': run['facts'],
            }):
                source = evidence[citation['evidence_id']]
                quote = ' '.join(citation['quote'].split())
                assert quote and quote in ' '.join(source['text'].split())
            saved_clauses = {clause['amendment']['id']: clause for clause in recorded[run['id']]['clauses']}
            for clause in run['clauses']:
                saved = saved_clauses[clause['amendment']['id']]
                assert clause['assessment'] == saved['assessment']
                assert clause['original_assessment'] == saved['original_assessment']
            proposals = {clause['amendment']['id']: clause['amendment']['proposed_text'] for clause in run['clauses']}
            for packet in run['escalations']:
                if not packet['stale'] and packet['version'] == run['version']:
                    assert all(clause['terms'] == proposals[clause['amendment_id']] for clause in packet['clauses'])
            for document in run['documents']:
                result = client.get(f'/api/runs/{run["id"]}/sources/{document["id"]}')
                assert result.status_code == 200
        assert not (tmp_path / 'extraction-cache').exists()
        assert not (tmp_path / 'uploads').exists()


def source_citations(value):
    if isinstance(value, dict):
        if 'evidence_id' in value and 'quote' in value:
            yield value
        for item in value.values():
            yield from source_citations(item)
    elif isinstance(value, list):
        for item in value:
            yield from source_citations(item)


def test_recorded_examples_keep_cover_notes_without_obsolete_ai_outputs():
    supplied = {matter['matter_id']: matter for matter in json.loads((ROOT / 'matters.json').read_text())}
    records = json.loads((ROOT / 'demo/reviews.json').read_text())
    obsolete = {'cover_note_assessment', 'cover_note_citations', 'cover_note_findings'}

    def check_outputs(value):
        if isinstance(value, dict):
            assert not obsolete.intersection(value)
            for item in value.values():
                check_outputs(item)
        elif isinstance(value, list):
            for item in value:
                check_outputs(item)

    for record in records:
        run = record['run']
        matter = MatterInput.model_validate(run['matter'])
        assert matter.cover_note == supplied[matter.matter_id]['cover_note']
        note_sources = [entry for entry in run['evidence'] if entry['source_id'] == 'cover_note']
        assert len(note_sources) == 1 and note_sources[0]['text'] == matter.cover_note
        assert note_sources[0]['kind'] == 'context'
        check_outputs(run)
