"""Keep evidence available when an AI review remains inconclusive."""
from copy import deepcopy

from .models import ClauseAssessment
from .policy import policy_catalog
from .workflow import WorkflowError

FAILED_STATUSES = {'needs_configuration', 'rate_limited', 'review_required', 'failed'}


def begin(run):
    if run['status'] not in FAILED_STATUSES:
        raise WorkflowError('This option is available after an AI review could not finish.')
    if not run['amendments'] or not policy_catalog(run['evidence'])['rules']:
        raise WorkflowError('Extract the amendments and playbook before reviewing the evidence.')
    if run.get('archived'):
        raise WorkflowError('Restore this matter before reviewing it.')
    # Preserve the earlier result without treating a rejected draft as an assessment.
    run['manual_failure'] = {'status': run['status'], 'error': run.get('error'),
                             'validation_errors': deepcopy(run.get('validation_errors', [])),
                             'clauses': deepcopy(run['clauses']), 'facts': deepcopy(run.get('facts', []))}
    previous = {clause['amendment']['id']: clause['original_assessment'] for clause in run['clauses']}
    drafts = {clause['amendment_id']: clause for clause in
              run.get('assessment_draft', {}).get('output', {}).get('clauses', [])}
    evidence = {entry['id']: entry for entry in run['evidence']}
    run['version'] += 1
    run['clauses'] = []
    for amendment in run['amendments']:
        empty = ClauseAssessment(
            amendment_id=amendment['id'], actual_change='', materiality='medium',
            classification=None, recommendation=None, rationale='',
            uncertainty=['The AI assessment is inconclusive.'],
            citations=[{'evidence_id': ref, 'quote': evidence[ref]['text']}
                       for ref in amendment['evidence_ids'] if ref in evidence],
        ).model_dump(mode='json')
        run['clauses'].append({
            'amendment': deepcopy(amendment), 'assessment': deepcopy(empty),
            'original_assessment': empty, 'confirmed': False, 'version': run['version'],
            'previous_assessment': deepcopy(previous.get(amendment['id']) or drafts.get(amendment['id'])),
            'previous_assessment_verified': amendment['id'] in previous,
        })
    for packet in run['escalations']:
        packet['stale'] = True
    run.update(manual_review=True, status='ready', stage='Review', error=None,
               validation_errors=[], reviewed=False, lifecycle='in_progress')
    run['summary']['stale'] = True
