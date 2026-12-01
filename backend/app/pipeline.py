"""Compose reusable skills with persistence and human-review controls."""
from __future__ import annotations
import json
import hashlib
import time
from copy import deepcopy
from .config import Settings
from .models import AssessmentOutput, ExtractionResult, MatterInput
from .model_client import ModelError, assessment_allowance
from .policy import reference_evidence
from .skills import load_instructions
from .skills.document_intelligence import extract_matter
from .skills.attachment_sections import plan_attachment_scans, scan_attachment_section
from .skills.matter_assessment import (AssessmentInput, AssessmentSelection, AssessmentTooLarge, assess_matter,
                                      combine_assessments, plan_assessment_batches)
from .skills.retrieve_evidence import requires_full_attachment_review
from .skills.sales_summary import SummaryInput, draft_sales_update
from .workflow import ACTORS, next_step
from .document_review import opened_versions
from .overview import classification_snapshot

MODEL_TASK_ATTEMPTS = 3
OVERLOAD_BACKOFF = (10, 30)


def handle_model_attempt_error(store, run, task, attempt, error: ModelError, *, batch=None) -> bool:
    """Record the outcome and wait only when another attempt is allowed."""
    store.event(run, 'agent', 'model_attempt_failed', json.dumps({
        'task': task, 'attempt': attempt, 'reason': str(error), 'http_status': error.http_status,
        'quotas': error.quotas, **error.request_metrics, **(batch or {}),
    }))
    if attempt >= MODEL_TASK_ATTEMPTS or error.retry_delay is None:
        return False
    if error.http_status == 503:
        delay = error.retry_delay or OVERLOAD_BACKOFF[attempt - 1]
    else:
        delay = max(error.retry_delay, 2 ** (attempt - 1))
    store.event(run, 'agent', 'model_retry_scheduled', json.dumps({
        'task': task, 'attempt': attempt + 1, 'delay_seconds': delay, **(batch or {}),
    }))
    time.sleep(delay)
    return True


def stage(store, run, status, label):
    run.update(status=status, stage=label, error=None)
    store.save(run, preserve_views=True)
    store.event(run, 'agent', 'stage_started', label)


def assess_with_retries(settings, store, run, inputs, *, batch=None):
    errors, output, correction_used = [], None, False
    batch = batch or {}
    for attempt in range(1, MODEL_TASK_ATTEMPTS + 1):
        try:
            result = assess_matter(settings, inputs, feedback=errors)
        except ModelError as error:
            if handle_model_attempt_error(store, run, 'assessment', attempt, error, batch=batch):
                continue
            raise
        if result.trace is not None:
            trace = {**result.trace, **batch}
            run['model_runs'].append(trace)
            store.event(run, 'agent', 'model_completed', json.dumps({**trace, 'attempt': attempt}))
        output, errors = result.output, result.errors
        run['validation_errors'] = errors
        if output is not None:
            if errors:
                run['assessment_draft'] = {
                    'version': run['version'], 'output': output.model_dump(mode='json'), 'errors': errors,
                }
            stage(store, run, 'validating', 'Checking evidence and policy conditions')
        store.event(run, 'system', 'validation_completed', json.dumps({
            'attempt': attempt, 'errors': errors, **batch,
        }))
        if not errors or correction_used:
            break
        correction_used = True
    if errors or output is None:
        raise ModelError('The assessment needs correction: ' + '; '.join(errors[:5]), 'review_required')
    return output


def review_attachment_sections(settings, store, run, inputs, overflow):
    if not requires_full_attachment_review(a.proposed_text for a in overflow.inputs.amendments):
        raise overflow
    pdf_ids = {doc.document_id for doc in inputs.matter.documents if doc.type in {'pdf', 'pdf_scanned'}}
    if any(issue.blocking and issue.source_id in pdf_ids for issue in inputs.issues):
        raise ModelError('A required attachment could not be read in full. Check the original and retry.',
                         'review_required')
    allowance = assessment_allowance(settings)
    if allowance is None:
        raise overflow
    requests = plan_attachment_scans(settings, inputs, allowance)
    if not requests:
        raise overflow
    findings = []
    for number, request in enumerate(requests, start=1):
        stage(store, run, 'assessing', f'Reviewing attachment sections ({number} of {len(requests)})')
        scope = {'attachment': request.source_name, 'part': number, 'parts': len(requests)}
        for attempt in range(1, MODEL_TASK_ATTEMPTS + 1):
            try:
                section_findings, trace = scan_attachment_section(settings, request)
                break
            except ModelError as error:
                if not handle_model_attempt_error(store, run, 'attachment_review', attempt, error, batch=scope):
                    raise
        findings.extend(section_findings)
        record = {**trace, **scope, 'task': 'attachment_review'}
        run['model_runs'].append(record)
        store.event(run, 'agent', 'model_completed', json.dumps({**record, 'attempt': attempt}))
    return inputs.model_copy(update={
        'reviewed_pdf_ids': {request.source_id for request in requests},
        'attachment_findings': findings,
    })


def assess_in_batches(settings, store, run, inputs):
    try:
        batches = plan_assessment_batches(settings, inputs)
    except AssessmentTooLarge as overflow:
        inputs = review_attachment_sections(settings, store, run, inputs, overflow)
        batches = plan_assessment_batches(settings, inputs)
    if len(batches) == 1 and not batches[0].is_batch:
        run.pop('assessment_progress', None)
        return assess_with_retries(settings, store, run, batches[0])
    config = settings.model_config()
    identity = {
        'inputs': inputs.model_dump(mode='json', exclude={'reviewed_pdf_ids'}),
        'reviewed_pdf_ids': sorted(inputs.reviewed_pdf_ids),
        'groups': [[amendment.id for amendment in batch.amendments] for batch in batches],
        'model': [config.get(key) for key in ('provider', 'model', 'assessment_effort')],
        'instructions': load_instructions('matter-assessment'),
        'schema': AssessmentSelection.model_json_schema(),
    }
    signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    progress = run.get('assessment_progress', {})
    if progress.get('signature') != signature:
        progress = run['assessment_progress'] = {'signature': signature, 'outputs': []}
    outputs = [AssessmentOutput.model_validate(value) for value in progress['outputs']]
    if outputs:
        store.event(run, 'agent', 'stage_started', f'Resuming with {len(outputs)} of {len(batches)} clause groups checked')
    for number, batch in enumerate(batches[len(outputs):], len(outputs) + 1):
        stage(store, run, 'assessing', f'Reviewing clause group {number} of {len(batches)}')
        checked = assess_with_retries(settings, store, run, batch, batch={
            'batch': number, 'batches': len(batches),
        })
        outputs.append(checked)
        progress['outputs'].append(checked.model_dump(mode='json'))
        store.save(run, preserve_views=True)
    output, errors = combine_assessments(inputs, outputs)
    run.pop('assessment_progress', None)
    run['validation_errors'] = errors
    store.event(run, 'system', 'validation_completed', json.dumps({'errors': errors, 'batches': len(batches)}))
    if errors:
        run['assessment_draft'] = {
            'version': run['version'], 'output': output.model_dump(mode='json'), 'errors': errors,
        }
        raise ModelError('The assessment needs correction: ' + '; '.join(errors[:5]), 'review_required')
    return output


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
    # Draft the summary from the reviewed position.
    payload = summary_context(run)
    known = {e['id'] for e in run['evidence']}
    cited = {citation['evidence_id'] for clause in run['clauses'] for citation in clause['assessment']['citations']}
    cited.update(evidence_id for clause in run['clauses'] for condition in clause['assessment']['conditions']
                 for evidence_id in condition['evidence_ids'])
    for clause in run['clauses']:
        assessment = clause['assessment']
        cited.update(citation['evidence_id'] for citation in assessment.get('rationale_citations') or [])
        for finding in assessment.get('cross_document_flags', []) + assessment.get('uncertainty', []):
            if isinstance(finding, dict):
                cited.update(citation['evidence_id'] for citation in finding.get('citations', []))
    allowed = known & cited
    inputs = SummaryInput(**payload, allowed_evidence_ids=sorted(allowed),
                          evidence=[entry for entry in run['evidence'] if entry['id'] in allowed])
    feedback = None
    for attempt in range(1, MODEL_TASK_ATTEMPTS + 1):
        try:
            summary, trace = draft_sales_update(settings, inputs, feedback=feedback)
            break
        except ModelError as error:
            if handle_model_attempt_error(store, run, 'summary', attempt, error):
                continue
            if error.status != 'review_required' or feedback is not None or attempt == MODEL_TASK_ATTEMPTS:
                raise
            feedback = str(error)
    draft = summary.model_dump(mode='json')
    if not (run['summary'].get('edited') or run['summary'].get('accepted') or run['reviewed']):
        run['summary'] = {**draft, 'edited': False, 'stale': False}
    run['summary']['ai_draft'] = draft
    run['model_runs'].append(trace)
    store.event(run, 'agent', 'summary_generated', json.dumps({**trace, 'attempt': attempt}))


def extraction_signature(snapshot: dict) -> str:
    # Ordering and omitted optional defaults do not change the captured evidence.
    data = ExtractionResult.model_validate(snapshot).model_dump(mode='json')
    for entry in data['evidence']:
        entry.pop('section_heading', None)  # A heading label does not change the source text or its location.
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
                                       settings.state_dir / 'extraction-cache',
                                       settings.state_dir / 'uploads', run_id)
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
                    'cover_note_findings': run.get('cover_note_findings', []),
                }))
                run['version'] += 1
                run.pop('assessment_draft', None)
                run.pop('assessment_progress', None)
                run.update(clauses=[], facts=[], cover_note_assessment='', cover_note_citations=[], cover_note_findings=[],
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
            output = assess_in_batches(settings, store, run, inputs)
            amendments = {a['id']: a for a in run['amendments']}
            run['clauses'] = [{'amendment': amendments[c.amendment_id], 'assessment': c.model_dump(mode='json'),
                'original_assessment': c.model_dump(mode='json'), 'confirmed': False, 'version': run['version']}
                for c in output.clauses]
            run['facts'] = [f.model_dump(mode='json') for f in output.facts]
            run['cover_note_assessment'] = output.cover_note_assessment
            run['cover_note_citations'] = [c.model_dump(mode='json') for c in output.cover_note_citations]
            run['cover_note_findings'] = [f.model_dump(mode='json') for f in output.cover_note_findings]
            run.pop('assessment_draft', None)
            run['validation_errors'] = []
            store.save(run, preserve_views=True)
        stage(store, run, 'summarizing', 'Preparing the deal summary')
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
