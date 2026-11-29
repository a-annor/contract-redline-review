"""One specialist's submitted requests and recorded decisions, without inference."""
from datetime import datetime

from . import workflow
from .overview import event_time
from .store import Store

DECISION_STATUSES = {'approve': 'accepted', 'decline': 'declined', 'return': 'returned'}


def request_dates(events: list[dict]) -> dict[str, datetime]:
    dates = {}
    for event in events:
        if event['action'] != 'escalation_submitted':
            continue
        timestamp = event_time(event.get('at'))
        submission_id = event.get('detail')
        if timestamp and isinstance(submission_id, str):
            dates[submission_id] = min(timestamp, dates.get(submission_id, timestamp))
    return dates


def build_decisions(records: list[dict], store: Store, actor_id: str) -> dict:
    identity = workflow.actor(actor_id)
    role = identity['role']
    if role == 'CC':
        raise workflow.WorkflowError('Select a specialist decision owner to view their decisions.')
    pending, completed, seen = [], [], set()
    for run in records:
        dates = request_dates(store.events(run['id']))
        clauses = {clause['amendment']['id']: clause for clause in run['clauses']}
        for submission in run['escalations']:
            active_packet = not submission['stale'] and submission['version'] == run['version']
            for request in submission['clauses']:
                if role not in request['roles']:
                    continue
                key = (run['id'], submission['id'], request['amendment_id'], role)
                if key in seen:
                    continue
                seen.add(key)
                clause = clauses.get(request['amendment_id'])
                relevant = bool(
                    clause and clause['assessment']['recommendation'] == 'escalate'
                    and role in clause['assessment']['approval_roles']
                )
                current = active_packet and relevant and not run.get('archived', False)
                value = request['decisions'].get(role)
                if value:
                    # Another person with the same role does not make this the
                    # selected actor's recorded decision or an actionable request.
                    if value.get('actor_id') != actor_id or value.get('decision') not in DECISION_STATUSES:
                        continue
                    status = DECISION_STATUSES[value['decision']]
                    decided = event_time(value.get('at'))
                    reason = value.get('reason') or ''
                else:
                    if not current or submission['submitted_by'] == actor_id:
                        continue
                    status, decided = 'needs_review', None
                    reason = request.get('rationale') or ''
                requested = dates.get(submission['id'])
                title = request.get('clause_title') or (
                    clause['amendment'].get('clause_title', '') if clause else ''
                )
                row = {
                    'id': ':'.join(key),
                    'submission_id': submission['id'],
                    'run_id': run['id'],
                    'merchant_name': run['matter']['merchant'].get('legal_name') or 'Unnamed merchant',
                    'clause_ref': request['clause_ref'],
                    'clause_title': title,
                    'status': status,
                    'requested_at': requested.isoformat() if requested else None,
                    'decided_at': decided.isoformat() if decided else None,
                    'version': submission['version'],
                    'current': current,
                    'reason': reason,
                    'target_signature': run['matter']['deal'].get('target_signature_date') or '',
                }
                (pending if status == 'needs_review' else completed).append(row)
    pending.sort(key=lambda row: (
        row['requested_at'] is None, row['requested_at'] or '',
        row['merchant_name'], row['clause_ref'], row['id'],
    ))
    completed.sort(key=lambda row: (
        row['decided_at'] is None,
        -event_time(row['decided_at']).timestamp() if row['decided_at'] else 0,
        row['merchant_name'], row['clause_ref'], row['id'],
    ))
    decisions = pending + completed
    counts = dict.fromkeys(['needs_review', 'accepted', 'declined', 'returned'], 0)
    for row in decisions:
        counts[row['status']] += 1
    return {'counts': counts, 'decisions': decisions}
