"""Local API. Business controls live on the server, not in disabled UI buttons."""
from __future__ import annotations
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Literal
from pathlib import Path
from contextlib import asynccontextmanager
from shutil import rmtree
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from .config import Settings
from .demo_inputs import load_demo_matters
from .demo_reviews import seed_demo_reviews
from .models import (CreateRun, MatterInput, ReviewAction, EvidenceView, ReviewCompletion, ClauseUpdate, SummaryUpdate,
                     IssueDisposition, EscalationDecision, EscalationSubmission, LifecycleUpdate)
from .store import Store
from . import workflow, manual_review
from .pipeline import process_run, refresh_summary, summary_context
from .model_client import ModelError
from .pdf_preview import PdfPageUnavailable, render_pdf_page
from .skills.document_intelligence import resolve_run_source
from .uploads import read_upload_form, save_uploads
from .overview import build_overview
from .decisions import build_decisions
from .document_review import record_document_open


def create_app(settings: Settings | None = None):
    settings = settings or Settings()
    database = settings.state_dir / 'reviews.sqlite3'
    first_start = not database.exists()
    store = Store(database)
    if first_start:
        seed_demo_reviews(store, settings.root / 'demo/reviews.json')
    uploads_root = settings.state_dir / 'uploads'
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

    def frozen_source_path(run, document):
        try:
            path = resolve_run_source(settings.input_root, document['filename'], uploads_root, run['id'])
            if document['source_hash'] and hashlib.sha256(path.read_bytes()).hexdigest() != document['source_hash']:
                raise ValueError('changed')
            return path
        except (ValueError, OSError):
            raise workflow.WorkflowError('This source changed or is unavailable. Start a new run to review the current file.') from None

    def source_integrity(run):
        for document in run['documents']:
            if not document['source_hash']:
                continue
            frozen_source_path(run, document)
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
                if not allow_processing and run['status'] in workflow.PROCESSING_STATUSES:
                    raise workflow.WorkflowError('Wait for processing to finish before changing this review.')
                audit_events = fn(run) or ()
            except workflow.WorkflowError as exc:
                store.event(run, action.actor_id, 'action_blocked', str(exc))
                raise
            store.save(run, audit_events=[(action.actor_id, *event) for event in audit_events])
            return workflow.detail(run, store)

    @app.get('/api/config')
    def config():
        model = settings.model_config()
        configured = bool(model['key'])
        return {'provider': model['provider'], 'model': model['model'], 'configured': configured, 'actors': workflow.ACTORS}

    @app.get('/api/matters')
    def matters():
        return [matter.model_dump(mode='json') for matter in load_demo_matters(settings.root)]

    @app.get('/api/overview')
    def overview(actor_id: str = 'gc-demo',
                 area: Literal['all', 'unassigned', 'HCL', 'GC', 'CR', 'FIN', 'HoP', 'HIS'] = 'all',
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

    def start_run(request: CreateRun, files: list[UploadFile] | None = None,
                  markup: UploadFile | None = None, *, replace_documents: bool = False):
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
        if replace_documents and markup is None and not matter.redlines:
            raise HTTPException(422, 'Upload a tracked-changes Word file to start this review.')
        run_id = uuid4().hex
        has_uploads = bool(files) or markup is not None
        if files is not None:
            documents = save_uploads(uploads_root / run_id, files, markup=markup) if has_uploads else []
            if replace_documents:
                # The current markup supplies the amendments when it is uploaded.
                matter = matter.model_copy(update={
                    'documents': documents, 'redlines': [] if markup is not None else matter.redlines,
                    'other_context': '',
                })
            else:
                matter.documents.extend(documents)
        try:
            run = store.create_run(request.title.strip(), matter.model_dump(mode='json'),
                                   request.actor_id, current_date, run_id=run_id)
        except Exception:
            if has_uploads:
                try:
                    store.get(run_id)
                except KeyError:
                    rmtree(uploads_root / run_id)
            raise
        run['lifecycle'] = 'in_progress'
        store.save(run)
        worker.submit(process_run, settings, store, run['id'])
        return workflow.detail(run,store)

    @app.post('/api/runs', status_code=201)
    def start(request: CreateRun):
        return start_run(request)

    async def start_with_uploads(request: Request, *, replace_documents: bool):
        form = await read_upload_form(request, allow_markup=replace_documents)
        try:
            fields = {'title', 'matter_id', 'actor_id'}
            file_fields = {'files', 'markup'} if replace_documents else {'files'}
            if set(form.keys()) - (fields | file_fields) or any(len(form.getlist(key)) != 1 for key in fields):
                raise HTTPException(422, 'Check the run title and merchant, then try again.')
            markups = form.getlist('markup')
            if len(markups) > 1 or (markups and not isinstance(markups[0], UploadFile)):
                raise HTTPException(422, 'Choose one tracked-changes Word file for the current markup.')
            files = form.getlist('files')
            if (not replace_documents and not files) or not all(isinstance(file, UploadFile) for file in files):
                raise HTTPException(422, 'Choose supporting files and try again.')
            try:
                parameters = CreateRun.model_validate({key: form[key] for key in fields})
            except ValidationError:
                raise HTTPException(422, 'Check the run title and merchant, then try again.') from None
            return await run_in_threadpool(start_run, parameters, files, markups[0] if markups else None,
                                           replace_documents=replace_documents)
        finally:
            await form.close()

    @app.post('/api/runs/with-documents', status_code=201)
    async def start_with_documents(request: Request):
        return await start_with_uploads(request, replace_documents=True)

    @app.post('/api/runs/with-supporting-documents', status_code=201)
    async def start_with_supporting_documents(request: Request):
        return await start_with_uploads(request, replace_documents=False)

    @app.get('/api/runs/{run_id}')
    def run_detail(run_id: str):
        return workflow.detail(get(run_id),store)

    @app.post('/api/runs/{run_id}/review/start')
    def start_user_review(run_id: str, request: ReviewAction):
        def change(run):
            if run['status'] != 'ready' or not run['clauses']:
                raise workflow.WorkflowError('Wait until the assessment is ready to begin review.')
            if run.get('review_started_version') != run['version']:
                run['review_started_version'] = run['version']
                store.event(run, request.actor_id, 'review_started', 'Opened the assessment')
        return mutation(run_id, request, change)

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

    @app.post('/api/runs/{run_id}/manual-review')
    def begin_manual_review(run_id: str, request: ReviewAction):
        def change(run):
            source_integrity(run)
            manual_review.begin(run)
            return [('manual_review_started', 'Counsel is completing the assessment manually; the AI review did not finish.')]
        return mutation(run_id, request, change)

    @app.post('/api/runs/{run_id}/evidence/{evidence_id}/view')
    def view(run_id: str, evidence_id: str, request: EvidenceView):
        def change(run):
            if not any(e['id']==evidence_id for e in run['evidence']):
                raise workflow.WorkflowError('Evidence not found.')
            opened = record_document_open(run, evidence_id, request.actor_id, workflow.ACTORS)
            if opened:
                store.event(run,request.actor_id,'document_opened',json.dumps(opened))
            if request.whole_document:
                return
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

    def update_summary(run, text):
        if run['status'] != 'ready' or not run['clauses']:
            raise workflow.WorkflowError('A valid assessment is required before editing its summary.')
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
            raise workflow.WorkflowError('The review needs supporting sources before a deal summary can be saved.')
        summary = run['summary']
        if 'ai_draft' not in summary and not summary['edited'] and summary['text'].strip():
            # Older reviews stored the generated draft as the current summary.
            summary['ai_draft'] = {'text': summary['text'], 'evidence_ids': summary['evidence_ids']}
            if 'findings' in summary:
                summary['ai_draft']['findings'] = summary['findings']
        changed = summary['text'] != text
        if changed or summary['stale']:
            summary.update(text=text,edited=summary['edited'] or changed,stale=False)
        if changed:
            # The AI's source selections do not establish support for counsel's new words.
            summary['evidence_ids'] = []
            summary.pop('findings', None)
        summary['accepted'] = True

    @app.put('/api/runs/{run_id}/summary')
    def edit_summary(run_id: str, request: SummaryUpdate):
        def change(run):
            if request.expected_sign_off_count is not None:
                decisions = sum(len(clause['decisions']) for packet in workflow.current_escalations(run)
                                for clause in packet['clauses'])
                if decisions != request.expected_sign_off_count:
                    raise workflow.WorkflowError(
                        'An escalation decision changed. Review the latest decision before saving the deal summary.'
                    )
            changed = run['summary']['text'] != request.text
            update_summary(run, request.text)
            if request.next_step is not None:
                run['summary']['accepted_next_step'] = request.next_step
            if changed:
                return [('summary_edited', 'Counsel accepted the edited deal summary.')]
            return [('summary_accepted', 'Counsel accepted the deal summary.')]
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
                message = 'The review service is busy. Your saved deal summary is unchanged. Please try again later.'
            elif exc.status == 'review_required':
                message = 'We couldn’t prepare a supported deal summary. Your saved text is unchanged. Edit it or try again.'
            else:
                message = 'We couldn’t refresh the deal summary. Your saved text is unchanged. Please try again later.'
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
    def complete(run_id: str, request: ReviewCompletion):
        def change(run):
            source_integrity(run)
            if request.submit_escalation and request.action != 'escalate':
                raise workflow.WorkflowError('Choose Escalate to submit an escalation.')
            if request.escalation_comments and not request.submit_escalation:
                raise workflow.WorkflowError('Submit the escalation to send its comments.')
            if request.submit_escalation and request.expected_summary_text is None:
                raise workflow.WorkflowError('Accept the deal summary before submitting an escalation.')
            if request.expected_summary_text is not None and request.summary_text is not None:
                raise workflow.WorkflowError('Accept the deal summary before saving this review.')

            decision = {'action': request.action, 'reason': request.reason,
                        'actor_id': request.actor_id, 'version': run['version']}

            summary = run['summary']
            requested_summary = request.expected_summary_text or request.summary_text
            if run['reviewed'] and requested_summary is not None:
                if workflow.current_review_decision(run) != decision or summary['text'].strip() != requested_summary:
                    raise workflow.WorkflowError('This review was already saved. Refresh to see the recorded decision.')
                if request.submit_escalation:
                    submissions = workflow.current_escalations(run)
                    if not submissions:
                        raise workflow.WorkflowError('This review was already saved. Submit the escalation from the saved review.')
                    submitted_comments = {
                        clause['amendment_id']: clause['counsel_comment']
                        for clause in submissions[-1]['clauses'] if 'counsel_comment' in clause
                    }
                    if request.escalation_comments is not None and submitted_comments != request.escalation_comments:
                        raise workflow.WorkflowError('This escalation was already submitted. Open it to see the recorded comments.')
                return  # The same save was already recorded.

            if request.expected_summary_text is not None:
                if (not summary.get('accepted', summary.get('edited', False)) or summary.get('stale')
                        or summary['text'].strip() != request.expected_summary_text):
                    raise workflow.WorkflowError('Recheck and accept the current deal summary before saving this review.')
                if summary.get('accepted_next_step') not in (None, request.action):
                    raise workflow.WorkflowError('Recheck and accept the deal summary for the selected next step before saving.')

            blockers = workflow.review_blockers(run) if request.summary_text is not None else workflow.gate(run)
            if blockers:
                raise workflow.WorkflowError(' '.join(blockers))
            suggested_step = workflow.next_step(run)
            if request.action != suggested_step:
                raise workflow.WorkflowError('The next step follows the clause decisions. Check the current review before saving.')
            if request.summary_text is not None and (
                    run['summary']['stale'] or run['summary']['text'] != request.summary_text):
                update_summary(run, request.summary_text)
            run['summary']['accepted'] = True
            run['review_decision'] = decision
            run['reviewed']=True
            details = {key: value for key, value in decision.items() if value is not None}
            if requested_summary is not None:
                details['message'] = 'Deal summary saved with the review.'
            audit_events = [('review_completed', json.dumps(details))]
            if request.submit_escalation:
                submission = workflow.submit_escalation(run, request.actor_id, request.escalation_comments)
                audit_events.append(('escalation_submitted', submission['id']))
            return audit_events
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
    def submit(run_id: str, request: EscalationSubmission):
        def change(run):
            source_integrity(run)
            submission=workflow.submit_escalation(run,request.actor_id,request.escalation_comments)
            return [('escalation_submitted', submission['id'])]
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

    def original_document_path(run: dict, source_id: str) -> Path:
        document=next((d for d in run['documents'] if d['id']==source_id),None)
        if not document:
            raise HTTPException(404,'Original document not found.')
        # A different missing attachment must not prevent inspecting this source.
        # Review completion still verifies the integrity of the entire pack.
        return frozen_source_path(run, document)

    @app.get('/api/runs/{run_id}/sources/{source_id}')
    def source(run_id: str,source_id: str):
        path = original_document_path(get(run_id), source_id)
        media={'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg',
               '.webp':'image/webp','.tif':'image/tiff','.tiff':'image/tiff','.bmp':'image/bmp',
               '.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}
        if path.suffix.lower() not in media:
            raise HTTPException(415,'Source type cannot be served.')
        return FileResponse(path,media_type=media[path.suffix.lower()],filename=path.name,
                            content_disposition_type='attachment' if path.suffix.lower()=='.docx' else 'inline',
                            headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, no-store'})

    @app.get('/api/runs/{run_id}/sources/{source_id}/pages/{page_number}', response_class=Response)
    def source_page(run_id: str, source_id: str, page_number: int,
                    highlights: str = Query(default='', max_length=1600)):
        run = get(run_id)
        path = original_document_path(run, source_id)
        if path.suffix.lower() != '.pdf':
            raise HTTPException(415, 'Page previews are available for PDF documents.')
        requested = set(highlights.split(',')) if highlights else set()
        passages = [item for item in run['evidence']
                    if item['id'] in requested and item['source_id'] == source_id and item.get('page') == page_number]
        try:
            image, page_count, boxes = render_pdf_page(path, page_number, passages)
        except IndexError:
            raise HTTPException(404, 'This page is outside the document.') from None
        except PdfPageUnavailable:
            raise HTTPException(422, 'This page could not be displayed. Use Open original to inspect the PDF.') from None
        return Response(image, media_type='image/png', headers={
            'X-PDF-Page-Count': str(page_count), 'X-PDF-Highlights': json.dumps(boxes),
            'X-Content-Type-Options': 'nosniff',
            'Cache-Control': 'private, no-store',
        })

    @app.get('/api/health')
    def health():
        return {'status':'ok'}

    built=settings.root/'frontend'/'dist'
    if built.exists():
        app.mount('/',StaticFiles(directory=built,html=True),name='frontend')
    return app

app=create_app()
