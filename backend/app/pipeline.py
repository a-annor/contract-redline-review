"""Compose reusable skills with persistence and human-review controls."""
from __future__ import annotations
import json
import hashlib
from copy import deepcopy
from .config import Settings
from .models import ExtractionResult, MatterInput
from .model_client import ModelError
from .policy import reference_evidence
from .skills.document_intelligence import extract_matter
from .skills.matter_assessment import AssessmentInput, assess_matter
from .skills.sales_summary import SummaryInput, draft_sales_update
from .workflow import ACTORS, next_step
from .document_review import opened_versions
from .overview import classification_snapshot


def stage(store, run, status, label):
    run.update(status=status, stage=label, error=None)
    store.save(run, preserve_views=True)
    store.event(run, 'agent', 'stage_started', label)


def summary_context(run: dict) -> dict:
    """Freeze the exact inputs used to draft a Sales update and check freshness."""
    return deepcopy({
        'merchant': run['matter']['merchant'],
        'next_step': next_step(run),
        'clauses': [
            {'clause_ref': clause['amendment']['clause_ref'], 'assessment': clause['assessment']}
            for clause in run['clauses']
        ],
        'escalations': [submission for submission in run['escalations'] if not submission['stale']],
        'issues': run['issues'],
    })


def refresh_summary(settings, store, run):
    # The summary sees the reviewed position, not a fresh unrestricted legal task.
    payload = summary_context(run)
    known = {e['id'] for e in run['evidence']}
    cited = {citation['evidence_id'] for clause in run['clauses'] for citation in clause['assessment']['citations']}
    cited.update(evidence_id for clause in run['clauses'] for condition in clause['assessment']['conditions']
                 for evidence_id in condition['evidence_ids'])
    inputs = SummaryInput(**payload, allowed_evidence_ids=sorted(known & cited))
    summary, trace = draft_sales_update(settings, inputs)
    run['summary'] = {'text': summary.text, 'evidence_ids': list(dict.fromkeys(summary.evidence_ids)),
                      'edited': False, 'stale': False}
    run['model_runs'].append(trace)
    store.event(run, 'agent', 'summary_generated', json.dumps(trace))


def extraction_signature(snapshot: dict) -> str:
    # Ordering and omitted optional defaults do not change the captured evidence.
    data = ExtractionResult.model_validate(snapshot).model_dump(mode='json')
    canonical = {key: sorted(items, key=lambda item: item['id']) for key, items in data.items()}
    return hashlib.sha256(json.dumps(canonical, sort_keys=True).encode()).hexdigest()


def process_run(settings: Settings, store, run_id: str):
    run = store.get(run_id)
    try:
        incomplete_documents = any(document['status'] in {'failed', 'partial'} for document in run['documents'])
        if not run['evidence'] or incomplete_documents:
            previous = {key: deepcopy(run[key]) for key in ('amendments', 'evidence', 'documents', 'issues')}
            stage(store, run, 'extracting', 'Reading documents and actual amendments')
            extracted = extract_matter(MatterInput.model_validate(run['matter']), settings.input_root,
                                       settings.state_dir / 'extraction-cache')
            refreshed = extracted.model_dump(mode='json')
            refreshed['evidence'].extend(e.model_dump(mode='json') for e in reference_evidence(settings.playbook_path, 'policy'))
            refreshed['evidence'].extend(e.model_dump(mode='json') for e in reference_evidence(settings.baseline_path, 'baseline'))
            prior_issues = {issue['id']: issue for issue in previous['issues']}
            for issue in refreshed['issues']:
                if issue['id'] in prior_issues:
                    for field in ('disposition', 'owner'):
                        issue[field] = prior_issues[issue['id']].get(field)
            if previous['evidence'] and extraction_signature(previous) != extraction_signature(refreshed):
                # Legacy passage views belong to the old extracted document, not
                # newly recovered pages that happen to share its file hash.
                run.setdefault('document_open_versions', opened_versions(run, ACTORS))
                # Recovered evidence may change any cross-document assessment. Keep
                # its old position in history and invalidate every dependent sign-off.
                store.event(run, 'system', 'assessment_invalidated', json.dumps({
                    'reason': 'Document extraction changed after retry.',
                    'clauses': run['clauses'], 'facts': run['facts'],
                    'cover_note_assessment': run['cover_note_assessment'],
                    'cover_note_citations': run['cover_note_citations'],
                }))
                run['version'] += 1
                run.update(clauses=[], facts=[], cover_note_assessment='', cover_note_citations=[],
                           validation_errors=[], reviewed=False, lifecycle='in_progress')
                run['summary']['stale'] = True
                for submission in run['escalations']:
                    submission['stale'] = True
                # Actual passage clicks and versioned document-open stamps remain
                # audit records; coverage itself excludes changed source versions.
            run.update(refreshed)
            store.save(run, preserve_views=True)
            store.event(run, 'agent', 'extraction_completed', f"{len(run['documents'])} documents; {len(run['amendments'])} actual amendments; {len(run['issues'])} issues")
        if not run['amendments']:
            raise ModelError('No amendments could be established. Check the input and extraction issues.', 'review_required')
        if not run['clauses']:
            stage(store, run, 'assessing', 'Assessing changes against policy and evidence')
            inputs = AssessmentInput.model_validate({
                key: run[key] for key in ('current_date', 'matter', 'amendments', 'evidence', 'issues')})
            errors = []
            output = None
            for attempt in range(2):
                result = assess_matter(settings, inputs, feedback=errors, previous_output=output)
                if result.trace is not None:
                    run['model_runs'].append(result.trace)
                    store.event(run, 'agent', 'model_completed', json.dumps({**result.trace, 'attempt': attempt+1}))
                # Keep a prior schema-valid output available for correction feedback.
                if result.output is not None:
                    output = result.output
                    stage(store, run, 'validating', 'Checking evidence and policy conditions')
                errors = result.errors
                store.event(run, 'system', 'validation_completed', json.dumps({'attempt': attempt+1, 'errors': errors}))
                if not errors:
                    break
            if errors or output is None:
                run['validation_errors'] = errors
                raise ModelError('The assessment needs correction: ' + '; '.join(errors[:5]), 'review_required')
            amendments = {a['id']: a for a in run['amendments']}
            run['clauses'] = [{'amendment': amendments[c.amendment_id], 'assessment': c.model_dump(mode='json'),
                'original_assessment': c.model_dump(mode='json'), 'confirmed': False, 'version': run['version']}
                for c in output.clauses]
            run['facts'] = [f.model_dump(mode='json') for f in output.facts]
            run['cover_note_assessment'] = output.cover_note_assessment
            run['cover_note_citations'] = [c.model_dump(mode='json') for c in output.cover_note_citations]
            run['validation_errors'] = []
            store.save(run, preserve_views=True)
        stage(store, run, 'summarizing', 'Preparing the Sales update')
        # Aggregation needs ready state, but the public status stays summarizing until saved.
        run['status'] = 'ready'
        if not run['summary'].get('edited'):
            try:
                refresh_summary(settings, store, run)
            except ModelError as exc:
                # Valid assessments remain reviewable even if the second API call is rate-limited.
                run['summary']['stale'] = True
                run['summary_error'] = str(exc)
                store.event(run, 'agent', 'summary_unavailable', str(exc))
        run.update(status='ready', stage='Ready for user review', error=None)
        store.save(run, preserve_views=True)
        store.event(run, 'agent', 'review_prepared', json.dumps({
            'message': 'Draft available; human review required',
            'classification_snapshot': classification_snapshot(run),
        }))
    except ModelError as exc:
        run.update(status=exc.status, stage='Action needed', error=str(exc))
        store.save(run, preserve_views=True)
        store.event(run, 'agent', 'run_blocked', str(exc))
    except Exception as exc:
        # Unexpected errors stay diagnosable by class without copying secret request bodies.
        run.update(status='failed', stage='Processing interrupted', error=f'Processing failed ({type(exc).__name__}). Check the local logs or retry.')
        store.save(run, preserve_views=True)
        store.event(run, 'system', 'run_failed', type(exc).__name__)
