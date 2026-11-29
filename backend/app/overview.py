"""GC workload and initial amendment classifications from recorded state, without inference."""
from datetime import date, datetime, timedelta, timezone
import json
from statistics import fmean

from . import workflow
from .policy import policy_catalog
from .store import Store

MATTER_STATUSES = (
    'processing', 'ready_for_review', 'in_progress', 'escalated', 'returned',
    'negotiated', 'signed',
)
AREAS = [{'value': 'all', 'label': 'All areas'}] + [
    {'value': actor['role'], 'label': actor['name']}
    for actor in workflow.ACTORS if actor['role'] != 'CC'
]
CLASSIFICATIONS = [
    {'id': 'within_standard', 'label': 'Within standard'},
    {'id': 'within_fallback', 'label': 'Within fallback'},
    {'id': 'outside_playbook', 'label': 'Outside playbook'},
    {'id': 'non_negotiable', 'label': 'Non-negotiable'},
]
WORKLOAD_EVENTS = {
    'run_created': 'new_matters',
    'review_completed': 'reviewed_matters',
    'matter_signed': 'signed_matters',
}
DECISION_STATUSES = {
    'approve': 'accepted', 'decline': 'declined', 'return': 'returned',
}


def event_time(value: str | None) -> datetime | None:
    try:
        timestamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return None


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def period_start(period: str, today: date) -> date | None:
    if period not in {'7', '30', '90', 'all'}:
        raise workflow.WorkflowError('Choose a period of 7, 30, 90 or all days.')
    return today - timedelta(days=int(period) - 1) if period != 'all' else None


def assessment_roles(assessment: dict, catalog: dict) -> set[str]:
    """Combine topic owners and required specialists for escalation."""
    roles = set(assessment.get('approval_roles', []))
    for ref in assessment.get('policy_refs', []):
        roles.update(catalog['escalation_routes'].get(ref, []))
    roles.update(catalog['fallbacks'].get(assessment.get('fallback_id'), {}).get('roles', []))
    return roles.intersection(catalog['roles']) - {'CC'}


def classification_snapshot(run: dict) -> list[dict]:
    """Freeze classification and source-owned roles when a review is prepared."""
    catalog = policy_catalog(run['evidence'])
    return [
        {
            'clause_ref': clause['amendment']['clause_ref'],
            'classification': clause.get('original_assessment', {}).get('classification'),
            'roles': sorted(assessment_roles(clause.get('original_assessment', {}), catalog)),
        }
        for clause in run['clauses']
    ]


def initial_classification_history(run: dict, events: list[dict], today: date) -> tuple[date | None, list[dict], bool]:
    prepared = []
    for event in events:
        timestamp = event_time(event.get('at'))
        if event['action'] == 'review_prepared' and timestamp and timestamp.date() <= today:
            prepared.append((timestamp, event))
    prepared.sort(key=lambda item: item[0])
    if not prepared:
        if any(event['action'] == 'assessment_invalidated' for event in events):
            return None, [], bool(run['clauses'])
        return None, classification_snapshot(run), bool(run['clauses'])
    first_time, first_event = prepared[0]
    detail = first_event.get('detail')
    if isinstance(detail, str):
        try:
            detail = json.loads(detail)
        except (ValueError, TypeError):
            detail = None
    if isinstance(detail, dict) and 'classification_snapshot' in detail:
        snapshot = detail['classification_snapshot']
        if isinstance(snapshot, list) and all(
            isinstance(row, dict) and isinstance(row.get('clause_ref'), str)
            and isinstance(row.get('roles'), list) for row in snapshot
        ):
            return first_time.date(), snapshot, bool(run['clauses'] and not snapshot)
        return None, [], True
    # Legacy originals are safe only if no reassessment replaced them. A newer
    # snapshot must never be substituted for an unknown first review.
    reassessed = any(event['action'] == 'assessment_invalidated' for event in events)
    versions = {event.get('version') for _, event in prepared}
    if reassessed or len(versions) > 1:
        return None, [], bool(run['clauses'])
    return first_time.date(), classification_snapshot(run), False


def build_overview(
    records: list[dict],
    store: Store,
    actor_id: str,
    area: str = 'all',
    period: str = '30',
    today: date | None = None,
) -> dict:
    if workflow.actor(actor_id)['role'] != 'GC':
        raise workflow.WorkflowError('The overview requires the General Counsel identity.')
    if area not in {item['value'] for item in AREAS}:
        raise workflow.WorkflowError('Choose a listed review area.')
    today = today or datetime.now(timezone.utc).date()
    start = period_start(period, today)
    status_counts = dict.fromkeys(MATTER_STATUSES, 0)
    completed_reviews = 0
    decision_states = {}
    workload, classified = {}, {}
    review_samples, review_omitted = [], 0
    missing_classification_history = set()

    for run in records:
        catalog = policy_catalog(run['evidence'])
        current_matches = area == 'all' or any(
            area in assessment_roles(clause['assessment'], catalog)
            for clause in run['clauses']
        )
        current = None
        if not run.get('archived', False) and current_matches:
            current = workflow.detail(run, store)
        if current and current['matter_status'] in status_counts:
            status_counts[current['matter_status']] += 1
            completed_reviews += int(current['reviewed'])
            for submission in run['escalations']:
                if submission['stale'] or submission['version'] != run['version']:
                    continue
                for clause in submission['clauses']:
                    for role in set(clause['roles']):
                        if area == 'all' or role == area:
                            key = (run['id'], submission['id'], clause['amendment_id'], role)
                            decision = clause['decisions'].get(role)
                            status = DECISION_STATUSES.get(decision.get('decision')) if decision else 'needs_review'
                            if status:
                                decision_states[key] = status
        # Archive changes queue visibility, not recorded history. Original topic
        # ownership prevents a later override from backdating a different cohort.
        events = current['events'] if current else store.events(run['id'])
        first_prepared, initial_snapshot, missing_history = initial_classification_history(run, events, today)
        if area != 'all' and not any(area in row['roles'] for row in initial_snapshot):
            continue
        if missing_history:
            missing_classification_history.add(run['id'])
        dated_events = [(event_time(event.get('at')), event) for event in events]
        dated_events.sort(key=lambda item: item[0] or datetime.max.replace(tzinfo=timezone.utc))
        created, completed = [], []
        reviewed_versions = set()
        for timestamp, event in dated_events:
            if not timestamp or timestamp.date() > today:
                continue
            day, action = timestamp.date(), event['action']
            if action == 'run_created':
                created.append(timestamp)
            elif action == 'review_completed':
                completed.append(timestamp)
            metric = WORKLOAD_EVENTS.get(action)
            if not metric:
                continue
            if action == 'review_completed':
                # Repeated Complete clicks for one version do not add work.
                version = event.get('version')
                if version in reviewed_versions:
                    continue
                reviewed_versions.add(version)
            if not start or day >= start:
                workload.setdefault(week_start(day), {}).setdefault(
                    metric, set(),
                ).add(run['id'])
        if completed:
            first_completion = min(completed)
            if not start or first_completion.date() >= start:
                if created and min(created) <= first_completion:
                    review_samples.append((first_completion - min(created)).total_seconds())
                else:
                    review_omitted += 1
        elif any(
            event['action'] == 'review_completed' and timestamp is None
            for timestamp, event in dated_events
        ):
            # An unknown completion date cannot be assigned to a period.
            review_omitted += 1
        initial_classes = {}
        for row in initial_snapshot:
            if area != 'all' and area not in row['roles']:
                continue
            if not first_prepared or (start and first_prepared < start):
                continue
            initial_classes.setdefault(row['clause_ref'], set()).add(row.get('classification'))
        known_classes = {item['id'] for item in CLASSIFICATIONS}
        for clause_ref, values in initial_classes.items():
            # Conflicting duplicate snapshots cannot supply one reliable position.
            if len(values) != 1 or not values.issubset(known_classes):
                missing_classification_history.add(run['id'])
                continue
            classification = next(iter(values))
            classified.setdefault(
                (week_start(first_prepared), classification), set(),
            ).add((run['id'], clause_ref))

    # Count only events inside the selected period, even in its partial weeks.
    observed_weeks = set(workload) | {week for week, _ in classified}
    first_week = week_start(start) if start else min(observed_weeks, default=None)
    weeks = [
        first_week + timedelta(days=offset)
        for offset in range(0, (today - first_week).days + 1, 7)
    ] if first_week else []
    decision_counts = {
        status: sum(value == status for value in decision_states.values())
        for status in ('needs_review', 'accepted', 'declined', 'returned')
    }
    return {
        'totals': {
            'matters': sum(status_counts.values()),
            'completed_reviews': completed_reviews,
            'waiting_decisions': decision_counts['needs_review'],
            'escalated_matters': status_counts['escalated'],
        },
        'status_counts': status_counts,
        # Count active submitted terms across all dates.
        'decision_counts': decision_counts,
        'filters': {'area': area, 'period': period, 'areas': AREAS, 'as_of': today.isoformat()},
        'weekly_counts': [
            {
                'date': week.isoformat(),
                **{
                    metric: len(workload.get(week, {}).get(metric, set()))
                    for metric in WORKLOAD_EVENTS.values()
                },
            }
            for week in weeks
        ],
        'classifications': CLASSIFICATIONS,
        'classification_trend': [
            {
                'date': week.isoformat(),
                'counts': {
                    item['id']: len(classified.get((week, item['id']), set()))
                    for item in CLASSIFICATIONS
                },
            }
            for week in weeks
        ],
        'turnaround': {
            'review': {
                'average_seconds': round(fmean(review_samples), 3) if review_samples else None,
                'sample_size': len(review_samples),
                'omitted_samples': review_omitted,
            },
        },
        'classification_history_omitted_matters': len(missing_classification_history),
    }
