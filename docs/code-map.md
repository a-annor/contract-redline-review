# Code map

The application is one controlled workflow. There are three skills, not three independent agents: capture evidence, assess the matter, then communicate the validated position. Ordinary Python functions own validation and human-review controls.

## Follow one run

| Step | Code | Responsibility |
|---|---|---|
| User starts a review | `frontend/src/NewRun.tsx`, `MerchantSearch.tsx`, `dealDetails.ts`, `api.ts` | Search supplied deal records, prefill read-only details and organised inputs, send a run request and show actual status. |
| Run orchestration | `backend/app/pipeline.py` | Coordinate evidence preparation, structured assessment, validation and summary, persisting stage outcomes rather than fabricating progress. |
| API and local configuration | `backend/app/main.py`, `config.py` | Validate requests, locate sources and read server-only model settings. The CLI uses the same engine for an external manifest. |
| Document intelligence | `backend/app/extraction.py`, `extractors/word.py`, `extractors/docling_reader.py` | Capture Word revisions and Docling/OCR passages, reconcile the tracker and retain source locations, versions and gaps. |
| Model connection | `backend/app/model_client.py` | Send structured assessment/summary requests to the configured provider, record usage and expose configuration/quota failures without leaking keys. |
| Policy checks | `backend/app/policy.py` | Keep source-linked contract-policy checks separate from matters and generic workflow logic. |
| Human review and escalation | `backend/app/workflow.py`, `document_review.py` | Calculate next step, require versioned source-document openings and clause confirmation, preserve overrides and enforce decisions on exact submitted terms. |
| Reviewed workbook | `backend/app/export.py` | Export the reviewed position, cited evidence and outstanding escalations after backend gate checks. |
| Personal worklists | `frontend/src/RunList.tsx`, `ReviewerWorklist.tsx`, `backend/app/decisions.py` | Separate the counsel matter queue from assigned reviewer requests and the selected person’s recorded decisions. The API retains individual clause decisions; the personal worklist groups them by submission and counts those grouped requests. |
| Leadership overview | `backend/app/overview.py`, `frontend/src/Overview.tsx` | Aggregate source-linked role areas, current work and timestamped historical activity; display weekly amendment classifications and average review turnaround. |
| Persistence | `backend/app/store.py` | Store runs, versions and chronological events in local SQLite; processing saves retain source openings recorded concurrently. |
| Evidence and decisions on screen | `frontend/src/MatterReview.tsx`, `ClauseDetail.tsx`, `EvidenceViewer.tsx` | Show the original/proposed wording beside assessments and original source evidence. |
| Summary and escalation UI | `frontend/src/SalesSummary.tsx`, `Escalations.tsx` | Edit the Sales update and inspect required role decisions without claiming employee authentication. |

Frontend snapshot ordering lives in `frontend/src/runSnapshot.ts`; it prevents older responses from replacing newer review state, including same-version sign-offs.

Shared request/output types are in `backend/app/models.py`; frontend types are in `frontend/src/types.ts`. Check the API contract before changing either side. Preserve original evidence and original AI proposals when recording human changes.

Interface colours live in `frontend/src/theme.css`. Component CSS and SVG charts reference these variables; the shared document icon is `frontend/public/favicon.svg`.

## Boundaries worth keeping

- Extraction reports what the files contain. It does not decide whether a contractual term is acceptable.
- Assessment proposes findings using the playbook and cited evidence. It cannot grant sign-off or mark user review complete.
- The summary communicates the validated position. It must not introduce new contractual findings.
- Backend functions enforce review and escalation rules even if someone bypasses a browser button.
- Demo IDs, merchant names and expected answers belong in loaders or evaluation fixtures, not runtime decision rules.
- Model failures, ambiguous sources and unsupported revisions are explicit states, not reasons to invent a result.

## Tests and local state

`tests/test_extraction.py` exercises actual and synthetic Word revisions, tracker reconciliation, filenames/IDs, missing sources, historical supporting documents and extraction caching. Other workflow tests exercise review gates, overrides, role decisions and persistence. Expected findings in `evaluation/` are evaluation data, never model instructions or a runtime answer lookup.

`var/` holds the SQLite store, extracted evidence caches and public model downloads. `.env` holds local credentials and is ignored. Neither is browser configuration or source data for a model prompt.

For reproducible execution, start with `scripts/setup.sh`, then `scripts/start.sh`. The start script runs backend and frontend together and cleans up both processes on exit. See the main [README](../README.md) for commands and the [evaluation report](evaluation.md) for observed evidence and limitations.
