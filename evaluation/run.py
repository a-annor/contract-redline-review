"""Evaluate contract-review outputs and save a replaceable local JSON report."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.config import Settings
from backend.app.demo_inputs import load_demo_matters
from backend.app.models import AssessmentOutput
from backend.app.pipeline import process_run
from backend.app.policy import normalise, validate_assessment
from backend.app.store import Store
from grounding import INSTRUCTIONS, judge
from workbook import write_workbook

OUTPUT = ROOT / 'var/evaluation'
REFERENCE = ROOT / 'evaluation/results/results.json'


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def citations_in(value):
    if isinstance(value, dict):
        if 'evidence_id' in value and 'quote' in value:
            yield value
        else:
            for child in value.values():
                yield from citations_in(child)
    elif isinstance(value, list):
        for child in value:
            yield from citations_in(child)


def automatic_checks(run: dict) -> dict:
    sources = {e['id']: e for e in run['evidence']}
    clauses = [c['assessment'] for c in run['clauses']]
    output = {
        'clauses': clauses, 'facts': run['facts'],
    }
    references = list(citations_in(output))
    draft = run['summary'].get('ai_draft', {})
    findings = draft.get('findings', [])
    references.extend(citations_in(findings))
    invalid = [c for c in references if c['evidence_id'] not in sources or
               not normalise(c['quote']) or
               normalise(c['quote']) not in normalise(sources[c['evidence_id']]['text'])]
    # New summaries carry source text per sentence; the combined IDs are an editing index.
    summary_refs = [] if findings else draft.get('evidence_ids', [])
    invalid_summary = [eid for eid in summary_refs if eid not in sources]
    actual = [a['id'] for a in run['amendments']]
    assessed = [c['amendment_id'] for c in clauses]
    errors = validate_assessment(AssessmentOutput.model_validate(output), run) if clauses else ['No usable assessment.']
    return {
        'coverage': bool(actual) and Counter(actual) == Counter(assessed),
        'amendments': len(actual), 'assessed': len(assessed),
        'recommendations': sum(bool(clause.get('recommendation')) for clause in clauses),
        'cited_recommendation_reasons': sum(
            bool(reason['text'].strip() and reason['citations'])
            for clause in clauses if clause.get('recommendation')
            and (reason := clause.get('recommendation_reason'))),
        'references': len(references) + len(summary_refs),
        'valid_references': len(references) + len(summary_refs) - len(invalid) - len(invalid_summary),
        'invalid_references': invalid, 'invalid_summary_references': invalid_summary,
        'policy_errors': errors,
        'summary_available': bool(draft.get('text')),
        'blocking_extraction_issues': [issue['message'] for issue in run['issues'] if issue['blocking']],
    }


def model_events(store, run_id):
    events = []
    for event in store.events(run_id):
        if event['action'] in {'model_completed', 'summary_generated', 'model_attempt_failed', 'validation_completed'}:
            events.append({'action': event['action'], **json.loads(event['detail'])})
    return events


def evaluate_matter(settings, store, matter):
    run = store.create_run(matter.merchant['legal_name'], matter.model_dump(mode='json'),
                           current_date=settings.current_date)
    started = time.monotonic()
    print(f"REVIEW {matter.matter_id}", flush=True)
    process_run(settings, store, run['id'])
    run = store.get(run['id'])
    seconds = round(time.monotonic() - started, 2)
    checks = automatic_checks(run)
    print(f"CHECK {matter.matter_id}: {run['status']}, {checks['assessed']}/{checks['amendments']} amendments", flush=True)
    complete = (run['status'] == 'ready' and checks['coverage'] and checks['summary_available']
                and checks['recommendations'] == checks['cited_recommendation_reasons']
                and not checks['policy_errors'] and not checks['blocking_extraction_issues'])
    grounding = judge(settings, store, run) if run['clauses'] else {
        'items': [], 'inputs': [], 'calls': [], 'error': 'No usable assessment to evaluate.'}
    print(f"GROUNDING {matter.matter_id}: {dict(Counter(i['status'] for i in grounding['items']))}", flush=True)
    return {'matter_id': matter.matter_id, 'merchant': matter.merchant['legal_name'],
            'run_id': run['id'], 'complete': complete, 'run_status': run['status'],
            'error': run.get('error'), 'seconds': seconds, 'checks': checks,
            'events': model_events(store, run['id']), 'grounding': grounding, 'run': run}


def save_report(report):
    temporary = OUTPUT / 'results.tmp'
    temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    temporary.replace(OUTPUT / 'results.json')


def reevaluate_saved(settings, store, report):
    """Run the evaluator on saved outputs; never invoke extraction or review generation."""
    report['evaluation_started_at'] = datetime.now(timezone.utc).isoformat()
    report['evaluation_finished_at'] = None
    report['judge_prompt_hash'] = hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:16]
    save_report(report)
    for matter in report['matters']:
        print('EVALUATE ' + matter['matter_id'], flush=True)
        matter['grounding'] = judge(settings, store, matter['run'])
        save_report(report)
        counts = dict(Counter(item['status'] for item in matter['grounding']['items']))
        print(f"RESULT {matter['matter_id']}: {counts}; error={matter['grounding']['error']}", flush=True)
    report['evaluation_finished_at'] = datetime.now(timezone.utc).isoformat()
    save_report(report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--report-only', action='store_true', help='Build Excel from saved results without model calls.')
    mode.add_argument('--evaluator-only', action='store_true', help='Evaluate saved reviews without regenerating them.')
    parser.add_argument('--input', type=Path, help='Saved results JSON for either of the modes above.')
    args = parser.parse_args()
    if args.input and not (args.report_only or args.evaluator_only):
        parser.error('Use --input with --report-only or --evaluator-only.')
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.report_only or args.evaluator_only:
        source = args.input or (OUTPUT / 'results.json' if (OUTPUT / 'results.json').exists() else REFERENCE)
        if not source.is_file():
            parser.error('Saved results were not found. Provide --input or run a new evaluation.')
        report = json.loads(source.read_text())
        if args.evaluator_only:
            reevaluate_saved(Settings(), Store(OUTPUT / 'review-runs.sqlite3'), report)
        else:
            save_report(report)
    else:
        settings = Settings()
        config = settings.model_config()
        # Replace only this runner's database. The app database and existing runs are untouched.
        database = OUTPUT / 'review-runs.sqlite3'
        database.unlink(missing_ok=True)
        store = Store(database)
        report = {
            'started_at': datetime.now(timezone.utc).isoformat(), 'finished_at': None,
            'git_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
            'models': {key: config[key] for key in ('model', 'summary_model', 'assessment_effort', 'summary_effort')},
            'versions': {str(path.relative_to(ROOT)): digest(path) for path in (
                ROOT / 'backend/app/skills/matter-assessment/SKILL.md',
                ROOT / 'backend/app/skills/matter_assessment.py', ROOT / 'backend/app/models.py',
                ROOT / 'backend/app/skills/sales-summary/SKILL.md',
                ROOT / 'backend/app/policy.py', ROOT / 'evaluation/run.py', ROOT / 'evaluation/grounding.py',
                ROOT / 'matters.json', ROOT / 'playbook.md')},
            'judge_prompt_hash': hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:16],
            'scope': 'Warm-cache sequential reviews. Automated grounding is not independently assessed legal accuracy.',
            'matters': [],
        }
        save_report(report)
        matters = load_demo_matters(ROOT)
        for matter in matters:
            report['matters'].append(evaluate_matter(settings, store, matter))
            save_report(report)
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        save_report(report)
    write_workbook(report, OUTPUT / 'evaluation.xlsx')
    print('REPORT ' + str(OUTPUT / 'results.json'), flush=True)
    print('WORKBOOK ' + str(OUTPUT / 'evaluation.xlsx'), flush=True)


if __name__ == '__main__':
    main()
