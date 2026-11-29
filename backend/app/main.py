"""Local API. Business controls live on the server, not in disabled UI buttons."""
from __future__ import annotations
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Literal
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from .config import Settings
from .demo_inputs import load_demo_matters
from .models import (CreateRun, MatterInput, ReviewAction, ClauseUpdate, SummaryUpdate,
                     IssueDisposition, EscalationDecision, AssessmentOutput, ClauseAssessment, LifecycleUpdate)
from .store import Store
from . import workflow
from .pipeline import process_run, refresh_summary, summary_context
from .model_client import ModelError
from .policy import validate_assessment
from .skills.document_intelligence import resolve_source
from .export import workbook
from .overview import build_overview
from .decisions import build_decisions
from .document_review import record_document_open


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    store = Store(settings.state_dir / 'reviews.sqlite3')
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='review')

    @asynccontextmanager
    async def lifespan(app):
        store.recover_interrupted()
        yield
        worker.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title='Counsel review', lifespan=lifespan)
    app.state.store, app.state.settings, app.state.worker = store, settings, worker

    @app.exception_handler(workflow.WorkflowError)
    def workflow_error(request, exc):
        return JSONResponse(status_code=409, content={'detail': str(exc)})

    def get(run_id):
        try:
            return store.get(run_id)
        except KeyError:
            raise HTTPException(404, 'Run not found.') from None

    def frozen_source_path(document):
        try:
            path = resolve_source(settings.input_root, document['filename'])
            if document['source_hash'] and hashlib.sha256(path.read_bytes()).hexdigest() != document['source_hash']:
                raise ValueError('changed')
            return path
        except (ValueError, OSError):
            raise workflow.WorkflowError('This source changed or is unavailable. Start a new run to review the current file.') from None

    def source_integrity(run):
        for document in run['documents']:
            if not document['source_hash']:
                continue
            frozen_source_path(document)
        for kind, path in [('policy', settings.playbook_path), ('baseline', settings.baseline_path)]:
            versions = {e['source_hash'] for e in run['evidence'] if e['kind'] == kind}
            if versions:
                try:
                    current = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    raise workflow.WorkflowError('The policy or standard contract is unavailable. Start a new run once restored.') from None
                if current not in versions:
                    raise workflow.WorkflowError('The policy or standard contract changed. Start a new run.')

    def mutation(run_id, action, fn, *, counsel=True, allow_signed=False, allow_processing=False):
        with store.lock:
            run = get(run_id)
            try:
                workflow.actor(action.actor_id)
                if counsel:
                    workflow.require_counsel(action.actor_id)
                workflow.check_version(run, action.expected_version)
                if not allow_signed:
                    workflow.require_editable(run)
                if not allow_processing and run['status'] in {'queued','extracting','assessing','validating','summarizing'}:
                    raise workflow.WorkflowError('Wait for processing to finish before changing this review.')
                fn(run)
            except workflow.WorkflowError as exc:
                store.event(run, action.actor_id, 'action_blocked', str(exc))
                raise
            store.save(run)
            return workflow.detail(run, store)

    @app.get('/api/config')
    def config():
        model = settings.model_config()
        return {'provider': model['provider'], 'model': model['model'], 'configured': bool(model['key']), 'actors': workflow.ACTORS}

    @app.get('/api/matters')
    def matters():
        return [matter.model_dump(mode='json') for matter in load_demo_matters(settings.root)]

    @app.get('/api/overview')
    def overview(actor_id: str = 'gc-demo',
                 area: Literal['all', 'HCL', 'GC', 'CR', 'FIN', 'HoP', 'HIS'] = 'all',
                 period: Literal['7', '30', '90', 'all'] = '30'):
        return build_overview(store.list(), store, actor_id, area=area, period=period)

    @app.get('/api/decisions')
    def decisions(actor_id: str = 'gc-demo'):
        return build_decisions(store.list(), store, actor_id)

    @app.get('/api/runs')
    def runs(include_archived: bool = False):
        fields = {'id','version','title','merchant_name','target_signature','status','stage','next_step','reviewed','escalated','matter_status','required_roles','progress','created_at','updated_at','error','archived','archived_at'}
        return [{k:v for k,v in workflow.detail(run,store).items() if k in fields}
                for run in store.list() if include_archived or not run['archived']]

    @app.post('/api/runs', status_code=201)
    def start(request: CreateRun):
        workflow.require_counsel(request.actor_id)
        matter = request.matter
        if matter is None:
            matter = next((MatterInput.model_validate(m) for m in matters() if m['matter_id']==request.matter_id), None)
        if matter is None:
            raise HTTPException(422, 'Provide a matter manifest or a valid demo matter ID.')
        current_date = request.current_date or settings.current_date
        try:
            date.fromisoformat(current_date)
        except ValueError:
            raise HTTPException(422, 'current_date must be YYYY-MM-DD.') from None
        if not request.title.strip():
            raise HTTPException(422, 'Enter a run title.')
        run = store.create_run(request.title.strip(), matter.model_dump(mode='json'), request.actor_id, current_date)
        run['lifecycle'] = 'in_progress'
        store.save(run)
        worker.submit(process_run, settings, store, run['id'])
        return workflow.detail(run,store)

    @app.get('/api/runs/{run_id}')
    def run_detail(run_id: str):
        return workflow.detail(get(run_id),store)

    def change_visibility(run_id, request, archived):
        # Archiving changes queue visibility, not terms or processing. It is also
        # available for signed reviews and does not cancel an in-flight worker.
        with store.lock:
            run = get(run_id)
            try:
                workflow.require_counsel(request.actor_id)
                workflow.check_version(run, request.expected_version)
                if run['archived'] == archived:
                    raise workflow.WorkflowError('This run is already archived.' if archived else 'This run is already in the active queue.')
                store.set_archived(run_id, archived)
            except workflow.WorkflowError as exc:
                store.event(run, request.actor_id, 'action_blocked', str(exc))
                raise
            store.event(run, request.actor_id, 'run_archived' if archived else 'run_restored',
                        'Hidden from the active queue; review retained.' if archived else 'Returned to the active queue.')
            return workflow.detail(get(run_id), store)

    @app.post('/api/runs/{run_id}/archive')
    def archive(run_id: str, request: ReviewAction):
        return change_visibility(run_id, request, True)

    @app.post('/api/runs/{run_id}/restore')
    def restore(run_id: str, request: ReviewAction):
        return change_visibility(run_id, request, False)

    @app.post('/api/runs/{run_id}/retry')
    def retry(run_id: str, request: ReviewAction):
        def change(run):
            if run['status'] in {'queued','extracting','assessing','validating','summarizing'}:
                raise workflow.WorkflowError('This run is already processing.')
            if run['status']=='ready':
                raise workflow.WorkflowError('This review is already available. Use the explicit summary refresh action if needed.')
            source_integrity(run)
            run.update(status='queued',stage='Queued',error=None)
            store.event(run,request.actor_id,'retry_requested','Resume using unchanged extracted evidence')
        result=mutation(run_id,request,change)
        worker.submit(process_run,settings,store,run_id)
        return result

    @app.post('/api/runs/{run_id}/evidence/{evidence_id}/view')
    def view(run_id: str, evidence_id: str, request: ReviewAction):
        def change(run):
            if not any(e['id']==evidence_id for e in run['evidence']):
                raise workflow.WorkflowError('Evidence not found.')
            opened = record_document_open(run, evidence_id, request.actor_id, workflow.ACTORS)
            if opened:
                store.event(run,request.actor_id,'document_opened',json.dumps(opened))
            views=run.setdefault('role_evidence_views',{}).setdefault(request.actor_id,[])
            if evidence_id not in views:
                views.append(evidence_id)
                store.event(run,request.actor_id,'evidence_viewed',evidence_id)
            if workflow.actor(request.actor_id)['role']=='CC' and evidence_id not in run['viewed_evidence_ids']:
                run['viewed_evidence_ids'].append(evidence_id)
        return mutation(run_id,request,change,counsel=False,allow_signed=True,allow_processing=True)

    @app.post('/api/runs/{run_id}/clauses/{amendment_id}/confirm')
    def confirm(run_id: str, amendment_id: str, request: ReviewAction):
        def change(run):
            source_integrity(run)
            workflow.confirm_clause(run,amendment_id)
            store.event(run,request.actor_id,'clause_confirmed',amendment_id)
        return mutation(run_id,request,change)

    @app.patch('/api/runs/{run_id}/clauses/{amendment_id}')
    def override(run_id: str, amendment_id: str, request: ClauseUpdate):
        def change(run):
            source_integrity(run)
            old,new=workflow.override_clause(run,amendment_id,request)
            store.event(run,request.actor_id,'clause_overridden',json.dumps({'amendment_id':amendment_id,'old':old,'new':new,'reason':request.rationale}))
        return mutation(run_id,request,change)

    @app.put('/api/runs/{run_id}/summary')
    def edit_summary(run_id: str, request: SummaryUpdate):
        def change(run):
            if run['status'] != 'ready' or not run['clauses']:
                raise workflow.WorkflowError('A valid assessment is required before editing its summary.')
            if not request.text.strip():
                raise workflow.WorkflowError('Enter a Sales summary.')
            clauses = summary_context(run)['clauses']
            source_ids = {
                citation['evidence_id']
                for clause in clauses for citation in clause['assessment']['citations']
            }
            source_ids.update(
                evidence_id
                for clause in clauses for condition in clause['assessment']['conditions']
                for evidence_id in condition['evidence_ids']
            )
            source_ids.intersection_update(evidence['id'] for evidence in run['evidence'])
            if not source_ids:
                raise workflow.WorkflowError('The review needs supporting sources before a Sales update can be saved.')
            run['summary'].update(text=request.text.strip(),evidence_ids=sorted(source_ids),edited=True,stale=False)
            store.event(run,request.actor_id,'summary_edited',
                        'User edited the Sales update; sources associated from the validated review.')
        return mutation(run_id,request,change)

    @app.post('/api/runs/{run_id}/summary/refresh')
    def regenerate_summary(run_id: str, request: ReviewAction):
        snapshot=get(run_id)
        workflow.require_counsel(request.actor_id)
        workflow.check_version(snapshot,request.expected_version)
        workflow.require_editable(snapshot)
        if snapshot['status']!='ready' or not snapshot['clauses']:
            raise workflow.WorkflowError('A valid assessment is required before refreshing its summary.')
        previous_summary = snapshot['summary'].copy()
        previous_context = summary_context(snapshot)
        try:
            refresh_summary(settings,store,snapshot)
        except ModelError as exc:
            store.event(snapshot,'agent','summary_unavailable',str(exc))
            if exc.status == 'rate_limited':
                message = 'The review service is busy. Your saved Sales update is unchanged. Please try again later.'
            elif exc.status == 'review_required':
                message = 'We couldn’t prepare a supported Sales update. Your saved text is unchanged. Edit it or try again.'
            else:
                message = 'We couldn’t refresh the Sales update. Your saved text is unchanged. Please try again later.'
            raise HTTPException(409,message) from None
        with store.lock:
            latest=get(run_id)
            workflow.check_version(latest,request.expected_version)
            workflow.require_editable(latest)
            if summary_context(latest) != previous_context:
                raise workflow.WorkflowError('The review decisions changed during generation. Refresh the summary again.')
            if latest['summary'] != previous_summary:
                raise workflow.WorkflowError('The summary changed during generation. Refresh before replacing it.')
            latest['summary']=snapshot['summary']
            latest['model_runs'].append(snapshot['model_runs'][-1])
            store.save(latest)
            return workflow.detail(latest,store)

    @app.post('/api/runs/{run_id}/issues/{issue_id}/disposition')
    def disposition(run_id: str, issue_id: str, request: IssueDisposition):
        def change(run):
            issue=next((i for i in run['issues'] if i['id']==issue_id),None)
            if not issue:
                raise workflow.WorkflowError('Processing issue not found.')
            issue.update(disposition=request.reason.strip(),owner=request.owner.strip())
            run['reviewed']=False
            store.event(run,request.actor_id,'issue_dispositioned',json.dumps({'issue_id':issue_id,'reason':request.reason,'owner':request.owner}))
        return mutation(run_id,request,change)

    @app.post('/api/runs/{run_id}/complete')
    def complete(run_id: str, request: ReviewAction):
        def change(run):
            source_integrity(run)
            blockers=workflow.gate(run)
            if blockers:
                raise workflow.WorkflowError(' '.join(blockers))
            run['reviewed']=True
            store.event(run,request.actor_id,'review_completed','Required citations and clause confirmations complete')
        return mutation(run_id,request,change)

    @app.post('/api/runs/{run_id}/lifecycle')
    def lifecycle(run_id: str, request: LifecycleUpdate):
        def change(run):
            source_integrity(run)
            workflow.record_lifecycle(run, request.status, request.actor_id)
            store.event(run, request.actor_id, f'matter_{request.status}',
                        f'User recorded {request.status} status for reviewed version {run["version"]}.')
        return mutation(run_id, request, change)

    @app.post('/api/runs/{run_id}/escalations')
    def submit(run_id: str, request: ReviewAction):
        def change(run):
            source_integrity(run)
            submission=workflow.submit_escalation(run,request.actor_id)
            store.event(run,request.actor_id,'escalation_submitted',submission['id'])
        return mutation(run_id,request,change)

    @app.post('/api/runs/{run_id}/escalations/{submission_id}/decisions')
    def decide(run_id: str, submission_id: str, request: EscalationDecision):
        with store.lock:
            run=get(run_id)
            try:
                workflow.require_editable(run)
                source_integrity(run)
                workflow.decide_escalation(run,submission_id,request)
            except workflow.WorkflowError as exc:
                store.event(run,request.actor_id,'action_blocked',str(exc))
                raise
            store.event(run,request.actor_id,'escalation_decided',json.dumps(request.model_dump()))
            store.save(run)
            return workflow.detail(run,store)

    @app.get('/api/runs/{run_id}/sources/{source_id}')
    def source(run_id: str,source_id: str):
        run=get(run_id)
        document=next((d for d in run['documents'] if d['id']==source_id),None)
        if not document:
            raise HTTPException(404,'Original document not found.')
        # A different missing attachment must not prevent inspecting this source.
        # Review completion still verifies the integrity of the entire pack.
        path=frozen_source_path(document)
        media={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
               '.webp':'image/webp','.tif':'image/tiff','.tiff':'image/tiff','.bmp':'image/bmp',
               '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
        if path.suffix.lower() not in media:
            raise HTTPException(415,'Source type cannot be served.')
        return FileResponse(path,media_type=media[path.suffix.lower()],filename=path.name,
                            content_disposition_type='attachment' if path.suffix.lower()=='.docx' else 'inline')

    @app.get('/api/runs/{run_id}/export.xlsx')
    def export(run_id: str,actor_id: str='counsel-demo'):
        with store.lock:
            workflow.require_counsel(actor_id)
            run=get(run_id)
            source_integrity(run)
            full=workflow.detail(run,store)
            if not full['can_export']:
                store.event(run,actor_id,'export_blocked','Complete review before export')
                raise workflow.WorkflowError('Complete user review before exporting.')
            store.event(run,actor_id,'review_exported','Reviewed Excel; pending sign-offs remain labelled')
            return Response(workbook(full),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                            headers={'Content-Disposition':'attachment; filename="review.xlsx"'})

    @app.get('/api/health')
    def health():
        return {'status':'ok'}

    built=settings.root/'frontend'/'dist'
    if built.exists():
        app.mount('/',StaticFiles(directory=built,html=True),name='frontend')
    return app

app=create_app()
