# Code map

Where to find the main behaviour when reading or changing the application.

## Runtime architecture

```mermaid
flowchart TD
    browser["React and TypeScript: counsel review and sign-off"] <--> api["FastAPI: sources, run status and user actions"]
    api --> workflow["Python workflow: confirmations, overrides and escalation authority"]
    api --> worker["Local worker thread: pipeline.py"]
    worker --> extract["Document intelligence: Word XML and Docling/OCR"]
    extract --> retrieve["Clause and definition links; optional local BGE ranking"]
    retrieve --> assess["Matter assessment skill"]
    assess --> validate["Python validation and next-step calculation"]
    validate --> summary["Deal summary skill"]
    assess --> client["Shared OpenAI Responses client"]
    summary --> client
    client --> openai["Configured assessment and summary models"]
    workflow <--> state["SQLite: reviews, decisions and event history"]
    worker <--> state
    extract <--> files["Original files, extraction cache and source locations"]
    retrieve <--> vectors["Local SQLite embedding cache"]
    demo["Recorded examples: demo/reviews.json"] -->|"Fresh database only"| state
    snapshots["Saved evaluation reviews"] --> evaluate["Standalone evaluator: structural checks and source support"]
    evaluate --> client
    evaluate --> reports["Evaluation JSON and Excel reports"]
```

Model responses return to the calling skill or evaluator. The pipeline controls runtime retries and persists progress. The browser polls the API. The [evaluation runner](../evaluation/README.md) can reuse completed reviews and checks short recommendation reasons, fuller findings and individual AI summary sentences against their own citations.

| Boundary | What runs there |
|---|---|
| Local extraction and retrieval | ZIP/XML reconstructs Word revisions. Docling extracts PDF/image paragraphs and page locations. Reference links are always available; BGE adds cosine-similarity ranking when its weights are installed with `setup.sh --warm-models`. |
| External model requests | The shared client sends selected evidence to the configured OpenAI model and receives structured JSON. Python attaches exact source text to review outputs. The source-support evaluator constrains verdicts to supplied IDs when the response schema fits and always checks each verdict's source scope. |
| Human decisions | Backend controls derive the next step from current clause positions, preserve overrides and freeze escalation terms. Counsel accepts or edits the deal summary before saving. Assigned reviewers approve or decline the submitted exception with a comment. A decline puts the matter back In progress. |
| Local persistence | SQLite stores runs and events. Ignored `var/` holds uploads, extraction/vector caches and new evaluation reports. Checked-in demo reviews and the reference evaluation remain separate snapshots. |

## One review, from input to decision

Backend paths below are under `backend/app/`; frontend paths are under `frontend/src/`.

| Step | Backend | Frontend |
|---|---|---|
| Select a deal, attach evidence and start a run | `demo_inputs.py`, `main.py`, `uploads.py` | `NewRun.tsx`, `MerchantSearch.tsx` |
| Read revisions, text and scans | `skills/document_intelligence.py`, `extractors/word.py`, `extractors/docling_reader.py` | `MatterDetails.tsx`, `EvidenceViewer.tsx` |
| Open PDF citations on the original page and highlight cited text | `main.py`, `pdf_preview.py` | `EvidenceViewer.tsx`, `PdfPagePreview.tsx`, `citations.ts` |
| Retrieve related clauses and evidence | `skills/retrieve_evidence.py`, `embeddings.py` | |
| Check a required PDF in sections when the assessment request is too large | `skills/attachment_sections.py`, `pipeline.py` | Processing tab in `MatterReview.tsx` |
| Assess amendments, check policy and show the short cited recommendation reason beside the fuller reasoning | `skills/matter_assessment.py`, `policy.py`, `model_client.py` | `ClauseAssessment.tsx` |
| Record a decision on an inconclusive assessment | `manual_review.py`, `workflow.py` | `InconclusiveDecision.tsx`, `ClauseDetail.tsx` |
| Confirm findings or record overrides | `workflow.py`, `document_review.py` | `MatterReview.tsx`, `ReviewDialogs.tsx` |
| Submit exceptions and record decisions | `workflow.py`, `decisions.py` | `Escalations.tsx`, `ReviewerWorklist.tsx`, `groupEscalations.ts` |
| Draft, edit or accept the deal summary; store per-sentence citations and show its sources together | `skills/sales_summary.py`, `pipeline.py`, `main.py` | `DealSummary.tsx`, `ClauseEvidence.tsx`, `OverallAssessment.tsx` |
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
| `evaluation/run.py`, `evaluation/grounding.py`, `evaluation/workbook.py` | Run coverage and citation checks, score source support and write reports to `var/evaluation/`. Checked-in reference results live in `evaluation/results/`. |
| `demo/reviews.json`, `backend/app/demo_reviews.py` | Recorded examples imported once into a fresh local database |
| `scripts/inventory.py` | Measure corpus size, formats and source characteristics |

Backend code enforces review and escalation gates. The model proposes findings; users make decisions. Personal escalation rows group a submission, while clause decisions remain separate.

Start with the [README](../README.md) for setup. Local state is in ignored `var/`; credentials belong in ignored `.env`.
