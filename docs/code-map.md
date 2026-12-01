# Code map

Where to find the main behaviour when reading or changing the application.

## One review, from input to decision

Backend paths below are under `backend/app/`; frontend paths are under `frontend/src/`.

| Step | Backend | Frontend |
|---|---|---|
| Select a deal, attach evidence and start a run | `demo_inputs.py`, `main.py`, `uploads.py` | `NewRun.tsx`, `MerchantSearch.tsx` |
| Read revisions, text and scans | `skills/document_intelligence.py`, `extractors/word.py`, `extractors/docling_reader.py` | `MatterDetails.tsx`, `EvidenceViewer.tsx` |
| Open PDF citations on the original page and highlight cited text | `main.py`, `pdf_preview.py` | `EvidenceViewer.tsx`, `PdfPagePreview.tsx`, `citations.ts` |
| Retrieve related clauses and evidence | `skills/retrieve_evidence.py`, `embeddings.py` | |
| Check a required PDF in sections when the assessment request is too large | `skills/attachment_sections.py`, `pipeline.py` | Processing tab in `MatterReview.tsx` |
| Assess amendments and check policy | `skills/matter_assessment.py`, `policy.py`, `model_client.py` | `ClauseAssessment.tsx`, `CoverNoteReview.tsx` |
| Confirm findings or record overrides | `workflow.py`, `document_review.py` | `MatterReview.tsx`, `ReviewDialogs.tsx` |
| Submit exceptions and record decisions | `workflow.py`, `decisions.py` | `Escalations.tsx`, `ReviewerWorklist.tsx`, `groupEscalations.ts` |
| Draft, edit or accept the deal summary with sentence-level AI citations | `skills/sales_summary.py`, `pipeline.py`, `main.py` | `DealSummary.tsx`, `ClauseEvidence.tsx`, `OverallAssessment.tsx` |
| Show queues and portfolio metrics | `main.py`, `overview.py` | `RunList.tsx`, `Overview.tsx` |

`pipeline.py` coordinates the three skills in `skills/`. Each skill has a typed Python callable and a named folder containing `SKILL.md`. The assessment and summary use their skill's Markdown instructions. The separate PDF section check has a focused prompt in `attachment_sections.py`. `model_client.py` calls the OpenAI Responses API, estimates input tokens with tiktoken and parses structured responses. `main.py` runs processing in a local worker thread. `cli.py` uses the same workflow for external manifests.

## Shared files

| File | Purpose |
|---|---|
| `backend/app/models.py`, `frontend/src/types.ts` | Input and output types |
| `backend/app/config.py` | Server settings and model configuration |
| `backend/app/store.py` | SQLite persistence and event history |
| `frontend/src/runSnapshot.ts` | Prevent older responses replacing newer state |
| `frontend/src/assessmentEvidence.ts` | Locate related clauses, sections and schedules in the run’s agreement sources |
| `frontend/src/theme.css` | Shared colours and typography |
| `tests/`, `frontend/src/*.test.mjs` | Backend and frontend tests |
| `evaluation/` | Standalone coverage, citation and source-support checks, saved under `var/evaluation/` |
| `scripts/inventory.py` | Measure corpus size, formats and source characteristics |

Backend code enforces review and escalation gates. The model proposes findings; users make decisions. Personal escalation rows group a submission, while clause decisions remain separate.

Start with the [README](../README.md) for setup. Local state is in ignored `var/`; credentials belong in ignored `.env`.
