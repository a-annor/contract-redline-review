"""Versioned document coverage, kept separate from actual passage-view history."""
from hashlib import sha256
import json


def document_key(evidence: dict) -> str:
    if evidence['kind'] in {'metadata', 'tracker'} or evidence['source_id'] == 'cover_note':
        return 'record:input'
    return f"document:{evidence['source_id']}"


def document_versions(evidence: list[dict]) -> dict[str, str]:
    groups = {}
    for item in evidence:
        groups.setdefault(document_key(item), []).append((
            item.get('source_hash', ''), item['id'], item['text'],
        ))
    return {
        key: sha256(json.dumps(sorted(passages), ensure_ascii=False).encode()).hexdigest()
        for key, passages in groups.items()
    }


def opened_versions(run: dict, actors: list[dict]) -> dict[str, dict[str, str]]:
    if 'document_open_versions' in run:
        return {actor_id: dict(stamps) for actor_id, stamps in run['document_open_versions'].items()}
    # Legacy compatibility only uses actually viewed IDs still present in this
    # run's evidence snapshot. Once explicit stamps exist, they are authoritative.
    versions = document_versions(run['evidence'])
    by_id = {item['id']: item for item in run['evidence']}
    actual_views = {actor_id: set(ids) for actor_id, ids in run.get('role_evidence_views', {}).items()}
    for actor in actors:
        if actor['role'] == 'CC':
            actual_views.setdefault(actor['id'], set()).update(run['viewed_evidence_ids'])
    return {
        actor_id: {document_key(by_id[evidence_id]): versions[document_key(by_id[evidence_id])]
                   for evidence_id in ids if evidence_id in by_id}
        for actor_id, ids in actual_views.items()
    }


def document_coverage(run: dict, actors: list[dict]) -> dict:
    versions = document_versions(run['evidence'])
    stamps = opened_versions(run, actors)
    actor_ids = {actor['id'] for actor in actors} | set(stamps)
    opened = {
        actor_id: sorted(key for key, version in stamps.get(actor_id, {}).items() if versions.get(key) == version)
        for actor_id in actor_ids
    }
    covered = {
        actor_id: sorted({item['id'] for item in run['evidence'] if document_key(item) in keys})
        for actor_id, keys in opened.items()
    }
    counsel_ids = [actor['id'] for actor in actors if actor['role'] == 'CC']
    return {
        'opened_document_keys': sorted({key for actor_id in counsel_ids for key in opened[actor_id]}),
        'role_opened_document_keys': opened,
        'document_covered_evidence_ids': sorted({item for actor_id in counsel_ids for item in covered[actor_id]}),
        'role_document_covered_evidence_ids': covered,
    }


def record_document_open(run: dict, evidence_id: str, actor_id: str, actors: list[dict]) -> dict | None:
    # Initialise every actor's legacy stamps before recording this new click.
    run.setdefault('document_open_versions', opened_versions(run, actors))
    item = next(item for item in run['evidence'] if item['id'] == evidence_id)
    key = document_key(item)
    version = document_versions(run['evidence'])[key]
    stamps = run['document_open_versions'].setdefault(actor_id, {})
    if stamps.get(key) == version:
        return None
    stamps[key] = version
    return {'document_key': key, 'source_version': version, 'evidence_id': evidence_id}


def required_document_keys(evidence: list[dict], required_ids: list[str]) -> list[str]:
    return sorted({document_key(item) for item in evidence if item['id'] in required_ids})
