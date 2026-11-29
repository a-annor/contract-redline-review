"""Human review controls and deterministic matter aggregation.

The model proposes a position. These functions enforce who can change it and
which version was actually reviewed, independently of the browser controls.
"""
from copy import deepcopy
from .policy import policy_catalog
from .store import now
from .document_review import document_coverage, required_document_keys

ACTORS = [
    {'id': 'counsel-demo', 'name': 'Commercial Counsel', 'role': 'CC'},
    {'id': 'hcl-demo', 'name': 'Head of Commercial Legal', 'role': 'HCL'},
    {'id': 'gc-demo', 'name': 'General Counsel', 'role': 'GC'},
    {'id': 'cr-demo', 'name': 'Credit Risk', 'role': 'CR'},
    {'id': 'fin-demo', 'name': 'Finance (Pricing)', 'role': 'FIN'},
    {'id': 'privacy-demo', 'name': 'Head of Privacy', 'role': 'HoP'},
    {'id': 'security-demo', 'name': 'Head of Information Security', 'role': 'HIS'},
]

class WorkflowError(ValueError):
    pass


def actor(actor_id):
    item = next((a for a in ACTORS if a['id'] == actor_id), None)
    if not item:
        raise WorkflowError('Unknown simulated identity.')
    return item


def require_counsel(actor_id):
    if actor(actor_id)['role'] != 'CC':
        raise WorkflowError('This action requires the Commercial Counsel identity.')


def check_version(run, expected):
    if run['version'] != expected:
        raise WorkflowError('The review changed. Refresh before continuing.')


def require_editable(run):
    if run.get('lifecycle') == 'signed':
        raise WorkflowError('This signed review is read-only. Start a new run for changes.')


def record_lifecycle(run, status, actor_id):
    require_counsel(actor_id)
    require_editable(run)
    if status not in {'negotiated', 'signed'}:
        raise WorkflowError('Choose negotiated or signed.')
    if not run['reviewed'] or gate(run) or next_step(run) != 'ready_to_sign':
        raise WorkflowError('Complete review and resolve all negotiation blockers and sign-offs first.')
    if status == 'signed' and run.get('lifecycle') != 'negotiated':
        raise WorkflowError('Record the matter as negotiated before recording it as signed.')
    if run.get('lifecycle') == status:
        raise WorkflowError('This matter already has that status.')
    # This records the user's matter status; it does not change reviewed terms.
    run['lifecycle'] = status


def find_clause(run, amendment_id):
    found = next((c for c in run['clauses'] if c['amendment']['id'] == amendment_id), None)
    if not found:
        raise WorkflowError('Clause assessment not found.')
    return found


def required_evidence(clause):
    assessment = clause['assessment']
    ids = set(clause['amendment']['evidence_ids'])
    ids.update(c['evidence_id'] for c in assessment['citations'])
    ids.update(i for c in assessment['conditions'] for i in c['evidence_ids'])
    return sorted(ids)


def current_decisions(run, amendment_id):
    for submission in reversed(run['escalations']):
        if submission['stale'] or submission['version'] != run['version']:
            continue
        clause = next((c for c in submission['clauses'] if c['amendment_id'] == amendment_id), None)
        if clause:
            return clause['decisions']
    return {}


def effective_action(run, clause):
    assessment = clause['assessment']
    action = assessment['recommendation']
    if action != 'escalate':
        return action
    roles = assessment['approval_roles']
    decisions = current_decisions(run, clause['amendment']['id'])
    if any(d['decision'] in {'decline', 'return'} for d in decisions.values()):
        return 'counter'
    if roles and all(decisions.get(r, {}).get('decision') == 'approve' for r in roles):
        return 'accept'
    return 'escalate'


def next_step(run):
    if not run['clauses'] or run['status'] != 'ready':
        return None
    actions = [effective_action(run, c) for c in run['clauses']]
    # Reviewing a missing source does not make its underlying facts known.
    material_gaps = any(i['blocking'] for i in run['issues'])
    uncertain = any(c['assessment']['uncertainty'] or c['assessment']['classification'] is None for c in run['clauses'])
    if 'escalate' in actions:
        return 'escalate'
    if any(a in {'counter', 'reject'} for a in actions):
        return 'negotiate'
    if None in actions or material_gaps or uncertain:
        return None
    return 'ready_to_sign'


def next_step_reason(run):
    step = next_step(run)
    if not run['clauses'] or run['status'] != 'ready':
        return 'A completed assessment is needed before choosing the matter’s next step.'
    if step == 'escalate':
        clauses, owners = [], set()
        for clause in run['clauses']:
            if effective_action(run, clause) != 'escalate':
                continue
            clauses.append(clause['amendment']['clause_ref'])
            decisions = current_decisions(run, clause['amendment']['id'])
            owners.update(role for role in clause['assessment']['approval_roles']
                          if decisions.get(role, {}).get('decision') != 'approve')
        names = [identity['name'] for identity in ACTORS if identity['role'] in owners]
        return f"Clauses {', '.join(dict.fromkeys(clauses))} need sign-off from {', '.join(names) or 'the required decision owner'}."
    if step == 'negotiate':
        clauses = [clause['amendment']['clause_ref'] for clause in run['clauses']
                   if effective_action(run, clause) in {'counter', 'reject'}]
        return f"Revised terms are needed for clauses {', '.join(dict.fromkeys(clauses))} before the matter can proceed."
    if step == 'ready_to_sign':
        return 'All proposed changes are acceptable under the current assessments, with no unresolved evidence or sign-offs.'
    return 'Material evidence or policy conditions remain unresolved, so readiness cannot be established.'


def gate(run):
    blockers = []
    if run['status'] != 'ready' or not run['clauses']:
        blockers.append('A valid assessment must be available before completing review.')
    if run['summary'].get('stale') or not run['summary'].get('text', '').strip():
        blockers.append('Reconcile the Sales summary with the current decisions before completing review.')
    covered = set(document_coverage(run, ACTORS)['document_covered_evidence_ids'])
    for clause in run['clauses']:
        if not clause['confirmed']:
            blockers.append(f"Clause {clause['amendment']['clause_ref']} is not confirmed.")
        if set(required_evidence(clause)) - covered:
            blockers.append(f"Clause {clause['amendment']['clause_ref']} has documents to open.")
    for issue in run['issues']:
        if issue['blocking'] and not (issue.get('disposition') and issue.get('owner')):
            blockers.append('Record a disposition and owner for each unavailable material source.')
    for submission in run['escalations']:
        if submission['stale']:
            continue
        for clause in submission['clauses']:
            if any(d['decision'] in {'decline', 'return'} for d in clause['decisions'].values()):
                blockers.append('Returned escalation terms require amendment before completing review.')
    return list(dict.fromkeys(blockers))


def detail(run, store):
    result = deepcopy(run)
    clauses = result['clauses']
    coverage = document_coverage(run, ACTORS)
    all_required = set()
    for clause in clauses:
        clause['required_evidence_ids'] = required_evidence(clause)
        clause['required_document_keys'] = required_document_keys(run['evidence'], clause['required_evidence_ids'])
        all_required.update(clause['required_evidence_ids'])
        clause['effective_action'] = effective_action(run, clause)
    blockers = gate(run)
    required_docs = set(required_document_keys(run['evidence'], list(all_required)))
    known_ids = {item['id'] for item in run['evidence']}
    pending = set()
    for clause in clauses:
        if effective_action(run, clause) == 'escalate':
            decisions = current_decisions(run, clause['amendment']['id'])
            pending.update(r for r in clause['assessment']['approval_roles'] if decisions.get(r, {}).get('decision') != 'approve')
    escalated = any(
        not submission['stale'] and submission['version'] == run['version']
        and any(role not in clause['decisions'] for clause in submission['clauses'] for role in clause['roles'])
        for submission in run['escalations']
    )
    returned = run['status'] == 'ready' and any(
        clause['assessment']['recommendation'] == 'escalate'
        and any(
            current_decisions(run, clause['amendment']['id']).get(role, {}).get('decision') == 'return'
            for role in clause['assessment']['approval_roles']
        )
        for clause in clauses
    )
    escalation_clauses = [
        clause for clause in clauses
        if clause['assessment']['recommendation'] == 'escalate'
    ]
    escalation_completed = run['status'] == 'ready' and bool(escalation_clauses) and all(
        clause['assessment']['approval_roles']
        and all(
            current_decisions(run, clause['amendment']['id']).get(role, {}).get('decision') in {'approve', 'decline'}
            for role in clause['assessment']['approval_roles']
        )
        for clause in escalation_clauses
    )
    lifecycle = run.get('lifecycle', 'in_progress')
    signed = lifecycle == 'signed'
    if lifecycle in {'negotiated', 'signed'}:
        matter_status = lifecycle
    elif run['status'] in {'needs_configuration', 'rate_limited', 'review_required', 'failed'}:
        matter_status = 'failed'
    elif returned:
        matter_status = 'returned'
    elif escalated:
        matter_status = 'escalated'
    elif escalation_completed:
        matter_status = 'escalation_completed'
    elif run['status'] == 'ready' and clauses and not run['reviewed']:
        matter_status = 'ready_for_review'
    else:
        matter_status = 'in_progress'
    result.update(
        merchant_name=run['matter']['merchant'].get('legal_name', 'Unnamed merchant'),
        target_signature=run['matter']['deal'].get('target_signature_date', ''),
        next_step=next_step(run), next_step_reason=next_step_reason(run),
        required_roles=sorted(pending), blockers=blockers,
        escalated=escalated, lifecycle=lifecycle,
        matter_status=matter_status,
        can_complete=bool(not signed and not blockers), can_export=bool(run['reviewed'] and not blockers),
        can_submit=bool(not signed and run['reviewed'] and not blockers and pending),
        progress={'confirmed': sum(c['confirmed'] for c in clauses), 'total': len(clauses),
                  'viewed': len(all_required & set(run['viewed_evidence_ids'])), 'required': len(all_required)},
        document_progress={
            'opened': len(required_docs & set(coverage['opened_document_keys'])),
            'total': len(required_docs),
            'available': bool(run['status'] == 'ready' and clauses and not run.get('validation_errors')
                              and not (all_required - known_ids)),
        },
        events=store.events(run['id']),
        **coverage,
    )
    return result


def confirm_clause(run, amendment_id):
    clause = find_clause(run, amendment_id)
    missing = set(required_evidence(clause)) - set(document_coverage(run, ACTORS)['document_covered_evidence_ids'])
    if missing:
        raise WorkflowError('Open all required documents for this clause before confirming it.')
    if run['status'] != 'ready':
        raise WorkflowError('A valid assessment is required.')
    clause['confirmed'] = True


def override_clause(run, amendment_id, update):
    require_editable(run)
    clause = find_clause(run, amendment_id)
    old = deepcopy(clause['assessment'])
    new = clause['assessment']
    if (new['hard_line'] or new['classification'] == 'non_negotiable') and update.recommendation in {'accept', 'escalate'}:
        raise WorkflowError('A non-negotiable term cannot be accepted or escalated for waiver.')
    if update.recommendation == 'accept':
        if new['classification'] == 'outside_playbook' or new['uncertainty'] or any(c['met'] is not True for c in new['conditions']):
            raise WorkflowError('Resolve policy eligibility or uncertainty before acceptance; use counter or escalation.')
        if any(i['blocking'] for i in run['issues']):
            raise WorkflowError('Missing material evidence prevents acceptance.')
    if update.recommendation == 'counter' and not (update.counter_language or '').strip():
        raise WorkflowError('Provide the proposed counter-language.')
    roles = policy_catalog(run['evidence'])['roles']
    if update.recommendation == 'escalate' and (not update.approval_roles or any(r not in roles or r == 'CC' for r in update.approval_roles)):
        raise WorkflowError('Select the named specialist roles required by the playbook.')
    candidate = {**new, 'recommendation': update.recommendation, 'rationale': update.rationale.strip(),
                 'counter_language': update.counter_language, 'approval_roles': update.approval_roles}
    # Overrides share the same source/authority checks as model proposals.
    from .models import AssessmentOutput
    from .policy import validate_assessment
    output = AssessmentOutput.model_validate({
        'clauses': [candidate if c is clause else c['assessment'] for c in run['clauses']],
        'facts': run.get('facts', []), 'cover_note_assessment': run.get('cover_note_assessment', ''),
        'cover_note_citations': run.get('cover_note_citations', []),
    })
    errors = validate_assessment(output, run)
    relevant = [e for e in errors if e.startswith(amendment_id + ':') or 'Unknown evidence' in e or 'Quote does not match' in e]
    if relevant:
        raise WorkflowError(' '.join(relevant))
    new.update(candidate)
    run['lifecycle'] = 'in_progress'
    run['version'] += 1
    clause['version'] += 1
    clause['confirmed'] = False
    run['reviewed'] = False
    run['summary']['stale'] = True
    for submission in run['escalations']:
        submission['stale'] = True
    return old, deepcopy(new)


def submit_escalation(run, actor_id):
    from uuid import uuid4
    if not run['reviewed'] or gate(run):
        raise WorkflowError('Complete the evidence and clause review before submitting.')
    if any(not s['stale'] and s['version'] == run['version'] for s in run['escalations']):
        raise WorkflowError('This version already has an escalation submission.')
    clauses = []
    for clause in run['clauses']:
        assessment = clause['assessment']
        if assessment['recommendation'] != 'escalate':
            continue
        if assessment['hard_line'] or assessment['classification'] == 'non_negotiable':
            raise WorkflowError('Hard lines cannot be submitted for waiver.')
        clauses.append({'amendment_id': clause['amendment']['id'], 'clause_ref': clause['amendment']['clause_ref'],
            'terms': assessment['counter_language'] or clause['amendment']['proposed_text'],
            'roles': assessment['approval_roles'], 'rationale': assessment['rationale'],
            'citations': deepcopy(assessment['citations']), 'assessment': deepcopy(assessment),
            'source_versions': {e['source_id']: e['source_hash'] for e in run['evidence']}, 'decisions': {}})
    if not clauses:
        raise WorkflowError('No terms currently require escalation.')
    submission = {'id': uuid4().hex, 'version': run['version'], 'submitted_by': actor_id,
                  'at': now(), 'clauses': clauses, 'stale': False}
    run['escalations'].append(submission)
    return submission


def decide_escalation(run, submission_id, request):
    submission = next((s for s in run['escalations'] if s['id'] == submission_id), None)
    if not submission or submission['stale'] or submission['version'] != run['version']:
        raise WorkflowError('This escalation version is stale or unavailable.')
    identity = actor(request.actor_id)
    if request.actor_id == submission['submitted_by']:
        raise WorkflowError('You cannot decide your own escalation.')
    clause = next((c for c in submission['clauses'] if c['amendment_id'] == request.amendment_id), None)
    if not clause or identity['role'] not in clause['roles']:
        raise WorkflowError('This role is not authorised for the submitted terms.')
    if identity['role'] in clause['decisions']:
        raise WorkflowError('This role already recorded a decision for these terms.')
    required = {c['evidence_id'] for c in clause['citations']}
    required.update(
        evidence_id
        for condition in clause.get('assessment', {}).get('conditions', [])
        for evidence_id in condition['evidence_ids']
    )
    covered = document_coverage(run, ACTORS)['role_document_covered_evidence_ids'].get(request.actor_id, [])
    if not required.issubset(covered):
        raise WorkflowError('Open the submitted documents before recording an escalation decision.')
    clause['decisions'][identity['role']] = {'decision': request.decision, 'reason': request.reason,
                                          'actor_id': request.actor_id, 'at': now()}
    run['summary']['stale'] = True
    if request.decision in {'decline', 'return'}:
        find_clause(run, request.amendment_id)['confirmed'] = False
        run['reviewed'] = False
    return clause
