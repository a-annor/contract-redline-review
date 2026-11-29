# Code map

Where to find the main behaviour when reading or changing the application.

## One review, from input to export

Backend paths below are under `backend/app/`; frontend paths are under `frontend/src/`.

| Step | Backend | Frontend |
|---|---|---|
| Select a deal and start a run | `demo_inputs.py`, `main.py` | `NewRun.tsx`, `MerchantSearch.tsx` |
| Read revisions, text and scans | `skills/document_intelligence.py`, `extractors/word.py`, `extractors/docling_reader.py` | `MatterDetails.tsx`, `EvidenceViewer.tsx` |
| Assess amendments and check policy | `skills/matter_assessment.py`, `policy.py`, `model_client.py` | `ClauseDetail.tsx` |
| Confirm findings or record overrides | `workflow.py`, `document_review.py` | `MatterReview.tsx`, `ReviewDialogs.tsx` |
| Submit exceptions and record decisions | `workflow.py`, `decisions.py` | `Escalations.tsx`, `ReviewerWorklist.tsx`, `groupEscalations.ts` |
| Draft or edit the Sales update | `skills/sales_summary.py`, `pipeline.py` | `SalesSummary.tsx` |
| Export the reviewed workbook | `export.py`, `main.py` | `MatterReview.tsx` |
| Show queues and portfolio metrics | `main.py`, `overview.py` | `RunList.tsx`, `Overview.tsx` |

`pipeline.py` coordinates the three skills in `skills/`. Each skill has a typed Python callable and a named folder containing `SKILL.md`. The two model-backed skills load only their selected Markdown instructions, leaving YAML metadata out of model requests. Provider requests live in `model_client.py`. `main.py` runs processing in a local worker thread. `cli.py` uses the same engine for external manifests.

## Shared files

| File | Purpose |
|---|---|
| `backend/app/models.py`, `frontend/src/types.ts` | Input and output types |
| `backend/app/config.py` | Server settings and model configuration |
| `backend/app/store.py` | SQLite persistence and event history |
| `frontend/src/runSnapshot.ts` | Prevent older responses replacing newer state |
| `frontend/src/theme.css` | Shared colours and typography |
| `tests/`, `frontend/src/*.test.mjs` | Backend and frontend tests |
| `scripts/inventory.py` | Measure corpus size, formats and source characteristics |

Backend code enforces review and escalation gates. The model proposes findings; users make decisions. Personal escalation rows group a submission, while clause decisions remain separate.

Start with the [README](../README.md) for setup. Local state is in ignored `var/`; credentials belong in ignored `.env`.
