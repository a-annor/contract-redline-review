"""Human review controls and deterministic matter aggregation.

The model proposes a position. These functions enforce who can change it and
which version was actually reviewed, independently of the browser controls.
"""
from copy import deepcopy
from textwrap import shorten
from .policy import normalise, policy_catalog
from .store import now
from .document_review import document_coverage, required_document_keys

PROCESSING_STATUSES = {'queued', 'extracting', 'assessing', 'validating', 'summarizing'}
RETURN_DECISIONS = {'decline', 'return'}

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
    has_escalation = bool(current_escalations(run))
    if status == 'negotiated' and has_escalation:
        raise WorkflowError('Record this matter as signed once the agreement has been signed.')
    if status == 'signed' and run.get('lifecycle') != 'negotiated' and not has_escalation:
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


def required_evidence(clause, run=None):
    if run and run.get('manual_review'):
        # With no usable AI selection, counsel reviews the supplied pack once.
        return sorted(entry['id'] for entry in run['evidence'])
    assessment = clause['assessment']
    ids = set(clause['amendment']['evidence_ids'])
    ids.update(c['evidence_id'] for c in assessment['citations'])
    ids.update(c['evidence_id'] for c in assessment.get('rationale_citations') or [])
    if reason := assessment.get('recommendation_reason'):
        ids.update(citation['evidence_id'] for citation in reason['citations'])
    for finding in assessment.get('cross_document_flags', []) + assessment.get('uncertainty', []):
        if isinstance(finding, dict):
            ids.update(c['evidence_id'] for c in finding['citations'])
    ids.update(i for c in assessment['conditions'] for i in c['evidence_ids'])
    return sorted(ids)


def current_escalations(run):
    return [submission for submission in run['escalations']
            if not submission['stale'] and submission['version'] == run['version']]


def current_decisions(run, amendment_id):
    for submission in reversed(current_escalations(run)):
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
    if any(d['decision'] in RETURN_DECISIONS for d in decisions.values()):
        return 'counter'
    if roles and all(decisions.get(r, {}).get('decision') == 'approve' for r in roles):
        return 'accept'
    return 'escalate'


def next_step(run):
    if not run['clauses'] or run['status'] != 'ready':
        return None
    actions = [effective_action(run, c) for c in run['clauses']]
    # Keep material gaps open until supporting evidence is available.
    material_gaps = any(i['blocking'] for i in run['issues'])
    uncertain = any(c['assessment']['uncertainty'] or c['assessment']['classification'] is None for c in run['clauses'])
    if 'escalate' in actions:
        return 'escalate'
    if any(a in {'counter', 'reject'} for a in actions):
        return 'negotiate'
    if None in actions or material_gaps or uncertain:
        return None
    return 'ready_to_sign'


def _negotiation_reasons(actions):
    blockers = [(clause, action) for clause, action in actions if action in {'counter', 'reject'}]
    blockers.sort(key=lambda item: (not item[0]['assessment'].get('hard_line'),
                                     item[0]['assessment'].get('materiality') != 'high'))
    reasons = []
    for clause, action in blockers[:2]:
        amendment, assessment = clause['amendment'], clause['assessment']
        ref = amendment['clause_ref']
        if assessment['recommendation'] == 'escalate':
            reasons.append(f'Revised terms are needed for clause {ref} after the escalation decision.')
            continue
        qualification = {
            'non_negotiable': ' (non-negotiable)',
            'outside_playbook': ' (outside the playbook)',
        }.get(assessment.get('classification'), '')
        reason = f'{action.capitalize()} clause {ref}{qualification}'
        wording = normalise(assessment.get('counter_language') or '') if action == 'counter' else ''
        if wording and len(wording) <= 160:
            ending = '' if wording.endswith(('.', '!', '?')) else '.'
            reasons.append(f'{reason} with ‘{wording}’{ending}')
            continue
        # Keep longer proposals whole in the clause review so qualifiers aren't lost.
        if wording:
            if wording == normalise(amendment.get('original_text') or ''):
                reason += ' by restoring the original wording'
            else:
                reason += ' using the proposed wording in the clause review'
        change = shorten(assessment.get('actual_change', ''), width=130, placeholder='…').rstrip('.')
        if wording and change:
            reasons.append(f'{reason}. Merchant request recorded as ‘{change}’.')
            continue
        reason += '.'
        if change:
            reason += f" {change}{'' if change.endswith(('…', '!', '?')) else '.'}"
        reasons.append(reason)
    if remaining := len(blockers) - len(reasons):
        reasons.append(f'{remaining} more clause{"s need" if remaining > 1 else " needs"} revised terms.')
    return reasons


def next_step_reason(run):
    step = next_step(run)
    if not run['clauses'] or run['status'] != 'ready':
        return 'A completed assessment is needed before choosing the matter’s next step.'
    if step == 'ready_to_sign':
        return 'All proposed changes are acceptable under the current assessments, with no unresolved evidence or sign-offs.'
    if step is None:
        return 'Material evidence or policy conditions remain unresolved, so readiness cannot be established.'

    actions = [(clause, effective_action(run, clause)) for clause in run['clauses']]
    by_owner = {}
    for clause, action in actions:
        if action != 'escalate':
            continue
        decisions = current_decisions(run, clause['amendment']['id'])
        pending = set(clause['assessment']['approval_roles']) - {
            role for role, decision in decisions.items() if decision.get('decision') == 'approve'
        }
        names = tuple(identity['name'] for identity in ACTORS if identity['role'] in pending)
        by_owner.setdefault(names, []).append(clause['amendment']['clause_ref'])
    reasons = []
    for names, refs in by_owner.items():
        refs = list(dict.fromkeys(refs))
        label, verb = ('Clause', 'needs') if len(refs) == 1 else ('Clauses', 'need')
        owners = ' and '.join(names) or 'the required decision owner'
        reasons.append(f"{label} {', '.join(refs)} {verb} sign-off from {owners}.")
    return ' '.join(reasons + _negotiation_reasons(actions))


def ai_recommendation(run):
    if run.get('manual_review'):
        return None
    if run['status'] != 'ready' or not run['clauses'] or any(
            not clause.get('original_assessment') for clause in run['clauses']):
        return None
    original = {
        **run,
        'clauses': [{**clause, 'assessment': clause['original_assessment']} for clause in run['clauses']],
        'escalations': [],
    }
    return {'action': next_step(original), 'reason': next_step_reason(original)}


def review_blockers(run):
    blockers = []
    if run['status'] != 'ready' or not run['clauses']:
        blockers.append('A valid assessment must be available before completing review.')
    covered = set(document_coverage(run, ACTORS)['document_covered_evidence_ids'])
    for clause in run['clauses']:
        if not clause['confirmed']:
            blockers.append(f"Clause {clause['amendment']['clause_ref']} is not confirmed.")
        if set(required_evidence(clause, run)) - covered:
            blockers.append(f"Clause {clause['amendment']['clause_ref']} has documents to open.")
    for issue in run['issues']:
        if issue['blocking'] and not (issue.get('disposition') and issue.get('owner')):
            blockers.append('Record a disposition and owner for each unavailable material source.')
    for submission in current_escalations(run):
        for clause in submission['clauses']:
            if any(d['decision'] in RETURN_DECISIONS for d in clause['decisions'].values()):
                blockers.append('Review the escalation comment and revise the terms before completing review.')
    return list(dict.fromkeys(blockers))


def summary_blockers(run):
    if run['summary'].get('stale') or not run['summary'].get('text', '').strip():
        return ['Update the deal summary to reflect the current decisions before completing review.']
    return []


def gate(run):
    return review_blockers(run) + summary_blockers(run)


def current_review_decision(run):
    decision = run.get('review_decision')
    return decision if decision and decision.get('version') == run['version'] else None


def _cited_escalation_roles(assessment, escalation_routes):
    routes = {tuple(escalation_routes[ref]) for ref in assessment['policy_refs']
              if (ref.startswith('PB-') or ref == 'G9') and escalation_routes.get(ref)}
    return list(next(iter(routes))) if len(routes) == 1 else []


def _conditional_approval_roles(assessment, escalation_routes):
    if (assessment['recommendation'] != 'counter' or assessment['classification'] != 'outside_playbook'
            or assessment['hard_line']):
        return []
    return _cited_escalation_roles(assessment, escalation_routes)


def inconclusive_escalation_roles(assessment, policy):
    if assessment['hard_line'] or assessment['classification'] == 'non_negotiable':
        return []
    fallback = policy['fallbacks'].get(assessment.get('fallback_id'), {})
    return ([role for role in fallback.get('roles', []) if role != 'CC']
            or _cited_escalation_roles(assessment, policy['escalation_routes']))


def detail(run, store):
    result = deepcopy({key: value for key, value in run.items() if key != 'assessment_progress'})
    clauses = result['clauses']
    coverage = document_coverage(run, ACTORS)
    policy = policy_catalog(run['evidence'])
    all_required = set()
    for clause in clauses:
        clause['inconclusive'] = is_inconclusive(clause)
        clause['can_escalate_inconclusive'] = bool(inconclusive_escalation_roles(clause['assessment'], policy))
        clause['required_evidence_ids'] = required_evidence(clause, run)
        clause['required_document_keys'] = required_document_keys(run['evidence'], clause['required_evidence_ids'])
        all_required.update(clause['required_evidence_ids'])
        clause['effective_action'] = effective_action(run, clause)
        clause['conditional_approval_roles'] = _conditional_approval_roles(
            clause['assessment'], policy['escalation_routes'])
    outstanding_reviews = review_blockers(run)
    blockers = outstanding_reviews + summary_blockers(run)
    required_docs = set(required_document_keys(run['evidence'], list(all_required)))
    known_ids = {item['id'] for item in run['evidence']}
    pending = set()
    for clause in clauses:
        if effective_action(run, clause) == 'escalate':
            decisions = current_decisions(run, clause['amendment']['id'])
            pending.update(r for r in clause['assessment']['approval_roles'] if decisions.get(r, {}).get('decision') != 'approve')
    submissions = current_escalations(run)
    escalated = any(role not in clause['decisions'] for submission in submissions
                   for clause in submission['clauses'] for role in clause['roles'])
    returned = any(
        current_decisions(run, clause['amendment']['id']).get(role, {}).get('decision') == 'return'
        for clause in clauses if clause['assessment']['recommendation'] == 'escalate'
        for role in clause['assessment']['approval_roles']
    )
    lifecycle = run.get('lifecycle', 'in_progress')
    signed = lifecycle == 'signed'
    decision = current_review_decision(run)
    if lifecycle in {'negotiated', 'signed'}:
        matter_status = lifecycle
    elif run['status'] in PROCESSING_STATUSES:
        matter_status = 'processing'
    elif run['status'] in {'needs_configuration', 'rate_limited', 'review_required', 'failed'}:
        matter_status = 'failed'
    elif run['status'] == 'ready' and returned:
        matter_status = 'returned'
    elif run['status'] == 'ready' and any(
            decision.get('decision') == 'decline'
            for clause in clauses for decision in current_decisions(run, clause['amendment']['id']).values()):
        matter_status = 'in_progress'
    elif run['status'] == 'ready' and submissions:
        matter_status = 'escalated'
    elif (run['status'] == 'ready' and clauses and not run['reviewed']
          and run.get('review_started_version') != run['version']):
        matter_status = 'ready_for_review'
    else:
        matter_status = 'in_progress'
    result.update(
        merchant_name=run['matter']['merchant'].get('legal_name', 'Unnamed merchant'),
        target_signature=run['matter']['deal'].get('target_signature_date', ''),
        next_step=next_step(run), next_step_reason=next_step_reason(run), ai_recommendation=ai_recommendation(run),
        required_roles=sorted(pending), blockers=blockers, review_blockers=outstanding_reviews,
        escalated=escalated, lifecycle=lifecycle,
        review_decision=decision,
        matter_status=matter_status,
        can_complete=bool(not signed and not blockers), review_complete=bool(run['reviewed'] and not blockers),
        can_submit=bool(not signed and not run.get('archived') and run['reviewed'] and not blockers
                        and pending and not submissions and (not decision or decision['action'] == 'escalate')),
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
    missing = set(required_evidence(clause, run)) - set(document_coverage(run, ACTORS)['document_covered_evidence_ids'])
    if missing:
        raise WorkflowError('Open all required documents for this clause before confirming it.')
    if run['status'] != 'ready':
        raise WorkflowError('A valid assessment is required.')
    if is_inconclusive(clause) and not clause.get('counsel_comment'):
        raise WorkflowError('Record your decision and comment before confirming this clause.')
    clause['confirmed'] = True


def is_inconclusive(clause):
    original = clause.get('original_assessment') or clause['assessment']
    return (original['classification'] is None or original['recommendation'] is None
            or bool(original.get('uncertainty')))


def override_clause(run, amendment_id, update):
    require_editable(run)
    clause = find_clause(run, amendment_id)
    old = deepcopy(clause['assessment'])
    new = clause['assessment']
    inconclusive = is_inconclusive(clause)
    if inconclusive:
        if update.recommendation == 'accept':
            raise WorkflowError('An inconclusive assessment cannot be accepted. Choose counter, escalate or reject.')
        missing = set(required_evidence(clause, run)) - set(document_coverage(run, ACTORS)['document_covered_evidence_ids'])
        if missing:
            raise WorkflowError('Open the required documents before recording your decision.')
    if (new['hard_line'] or new['classification'] == 'non_negotiable') and update.recommendation in {'accept', 'escalate'}:
        raise WorkflowError('A non-negotiable term cannot be accepted or escalated for waiver.')
    if update.recommendation == 'accept':
        if new['classification'] == 'outside_playbook' or new['uncertainty'] or any(c['met'] is not True for c in new['conditions']):
            raise WorkflowError('Resolve policy eligibility or uncertainty before acceptance; use counter or escalation.')
        if any(i['blocking'] for i in run['issues']):
            raise WorkflowError('Missing material evidence prevents acceptance.')
    roles = update.approval_roles
    wording = (update.counter_language or '').strip() or None
    if update.recommendation == 'escalate':
        policy = policy_catalog(run['evidence'])
        fallback = policy['fallbacks'].get(old.get('fallback_id'), {})
        specialist_roles = [role for role in fallback.get('roles', []) if role != 'CC']
        roles = (inconclusive_escalation_roles(old, policy) if inconclusive else
                 roles or old['approval_roles'] or specialist_roles or _cited_escalation_roles(old, policy['escalation_routes']))
        if not roles or any(role not in policy['roles'] or role == 'CC' for role in roles):
            raise WorkflowError('The cited playbook rules do not identify the sign-off route for these terms.')
        if old['recommendation'] == 'escalate' and 'counter_language' not in update.model_fields_set:
            wording = old['counter_language']
    candidate = {**new, 'recommendation': update.recommendation, 'recommendation_reason': None,
                 'rationale': update.rationale.strip(),
                 'rationale_citations': [], 'counter_language': wording, 'approval_roles': roles}
    if not inconclusive:
        # Overrides share the same source/authority checks as model proposals.
        from .models import AssessmentOutput
        from .policy import validate_assessment
        output = AssessmentOutput.model_validate({
            'clauses': [candidate if c is clause else c['assessment'] for c in run['clauses']],
            'facts': run.get('facts', []),
        })
        errors = validate_assessment(output, run, counsel_override_id=amendment_id)
        relevant = [e for e in errors if e.startswith(amendment_id + ':') or 'Unknown evidence' in e or 'Quote does not match' in e]
        if relevant:
            raise WorkflowError(' '.join(relevant))
    new.update(candidate)
    clause['counsel_comment'] = update.rationale.strip()
    run['lifecycle'] = 'in_progress'
    run['version'] += 1
    clause['version'] += 1
    clause['confirmed'] = inconclusive
    run['reviewed'] = False
    run['summary']['stale'] = True
    for submission in run['escalations']:
        submission['stale'] = True
    return old, deepcopy(new)


def submit_escalation(run, actor_id, comments=None):
    from uuid import uuid4
    if run.get('archived'):
        raise WorkflowError('Restore this matter before submitting an escalation.')
    if not run['reviewed'] or gate(run):
        raise WorkflowError('Complete the evidence and clause review before submitting.')
    decision = current_review_decision(run)
    if decision and decision['action'] != 'escalate':
        raise WorkflowError('The recorded counsel decision does not request escalation.')
    if current_escalations(run):
        raise WorkflowError('This version already has an escalation submission.')
    clauses = []
    for clause in run['clauses']:
        assessment = clause['assessment']
        if assessment['recommendation'] != 'escalate':
            continue
        if assessment['hard_line'] or assessment['classification'] == 'non_negotiable':
            raise WorkflowError('Hard lines cannot be submitted for waiver.')
        # Counter-language is an alternative for negotiation, not the merchant's exception.
        packet = {'amendment_id': clause['amendment']['id'], 'clause_ref': clause['amendment']['clause_ref'],
            'terms': clause['amendment']['proposed_text'],
            'roles': assessment['approval_roles'], 'rationale': assessment['rationale'],
            'citations': deepcopy(assessment['citations']), 'assessment': deepcopy(assessment),
            'source_versions': {e['source_id']: e['source_hash'] for e in run['evidence']}, 'decisions': {}}
        if comment := clause.get('counsel_comment'):
            packet['counsel_comment'] = comment
        clauses.append(packet)
    if not clauses:
        raise WorkflowError('No terms currently require escalation.')
    if comments is not None:
        amendment_ids = {clause['amendment_id'] for clause in clauses}
        if comments.keys() != amendment_ids:
            raise WorkflowError('Add a comment for each clause you are escalating.')
        for clause in clauses:
            clause['counsel_comment'] = comments[clause['amendment_id']]
    submission = {'id': uuid4().hex, 'version': run['version'], 'submitted_by': actor_id,
                  'at': now(), 'clauses': clauses, 'stale': False}
    if decision:
        submission['review_decision'] = deepcopy(decision)
    run['escalations'].append(submission)
    return submission


def decide_escalation(run, submission_id, request):
    if run.get('archived'):
        raise WorkflowError('Commercial Counsel must restore this matter before a decision can be recorded.')
    submission = next((s for s in run['escalations'] if s['id'] == submission_id), None)
    if not submission or submission['stale'] or submission['version'] != run['version']:
        raise WorkflowError('This escalation version is stale or unavailable.')
    identity = actor(request.actor_id)
    if request.actor_id == submission['submitted_by']:
        raise WorkflowError('You cannot decide your own escalation.')
    clause = next((c for c in submission['clauses'] if c['amendment_id'] == request.amendment_id), None)
    if not clause or identity['role'] not in clause['roles']:
        raise WorkflowError('This role is not authorised for the submitted terms.')
    current_clause = find_clause(run, request.amendment_id)
    if clause['terms'] != current_clause['amendment']['proposed_text']:
        raise WorkflowError('The submitted terms differ from the current proposal. Ask Commercial Counsel to review and resubmit.')
    if identity['role'] in clause['decisions']:
        raise WorkflowError('This role already recorded a decision for these terms.')
    required = {c['evidence_id'] for c in clause['citations']}
    required.update(
        evidence_id
        for condition in clause.get('assessment', {}).get('conditions', [])
        for evidence_id in condition['evidence_ids']
    )
    available = {evidence['id'] for evidence in run['evidence']}
    if not required.issubset(available):
        raise WorkflowError('Some submitted evidence is unavailable.')
    clause['decisions'][identity['role']] = {'decision': request.decision, 'reason': request.reason,
                                          'actor_id': request.actor_id, 'at': now()}
    run['summary']['stale'] = True
    if request.decision in RETURN_DECISIONS:
        find_clause(run, request.amendment_id)['confirmed'] = False
        run['reviewed'] = False
    return clause
