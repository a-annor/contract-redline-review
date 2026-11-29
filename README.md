# Verity

Intelligent contract review and negotiation support.

A local, evidence-led review tool for commercial counsel. It reads actual Word amendments and supporting documents, proposes a playbook assessment, and helps a user inspect sources, record decisions and escalate exceptions. The supplied companies and documents are fictional.

The application uses one controlled workflow with three skills: **[document intelligence](backend/app/skills/document-intelligence/SKILL.md)**, **[matter assessment](backend/app/skills/matter-assessment/SKILL.md)** and **[Sales summary](backend/app/skills/sales-summary/SKILL.md)**. User review, escalation authority and export gates are enforced by application code.

| Reusable skill | Entry point | Contract |
|---|---|---|
| Document intelligence | `extract_matter` | [Source capture and revision reconciliation](backend/app/skills/document-intelligence/SKILL.md) |
| Matter assessment | `assess_matter` | [Cited assessment and policy checks](backend/app/skills/matter-assessment/SKILL.md) |
| Sales summary | `draft_sales_update` | [Update from validated findings](backend/app/skills/sales-summary/SKILL.md) |

Each skill is callable without a run database or UI. The two model-backed skills load their instructions from their own `SKILL.md`. The workflow permits one assessment correction and owns saved state, user edits and approvals. Parsers, policy checks and the inventory script are supporting components.

**Validation status:** extraction and workflow checks pass. Live assessment accuracy has not yet been evaluated; the selected endpoint was unavailable.

## Run locally

Requirements: **Python 3.11+**, **Node.js 24 LTS** with npm, and internet access for dependencies, public extraction-model downloads and live AI review. Vite also supports Node 20.19+ or 22.12+.

```bash
./scripts/setup.sh --warm-models
# Add your selected provider key to .env using your editor.
./scripts/start.sh
```

Open [the review app](http://127.0.0.1:5173). API documentation is at [localhost:8000/docs](http://127.0.0.1:8000/docs). Press Ctrl+C in the terminal to stop both services.

Setup creates a project-local `.venv`, installs pinned direct Python dependencies and the locked frontend dependencies, and creates `.env` only if it is absent. It never prints or overwrites existing credentials. To choose a specific Python interpreter:

```bash
REDLINE_PYTHON=python3.11 ./scripts/setup.sh --warm-models
```

`--warm-models` prepares the Docling PDF/image pipelines and verifies sample extraction. It downloads public layout/OCR models and reports the warm-up time separately from dependency setup. Without the flag, models download during the first extraction. Models, evidence caches and SQLite state live under ignored `var/`; initial setup depends on network and machine speed. A credential-free fresh source snapshot completed setup in **191.96 seconds (3 minutes 12 seconds)** on Python 3.11.11 / Node 24.22.3, including fresh dependency and extraction-model downloads. Timing varies by machine and network.

### Model configuration

The configured starting endpoint is OpenRouter's `openai/gpt-oss-120b:free`. It returned HTTP 404 during a synthetic-data availability check. Live evaluation is paused. An available endpoint must be explicitly selected before live review resumes; no replacement has been chosen. The configuration shape is:

```dotenv
MODEL_PROVIDER=openrouter
OPENROUTER_API_KEY=your_key_here
LLM_MODEL=openai/gpt-oss-120b:free
```

The backend requires an explicitly `:free` OpenRouter model and requests zero-priced providers with automatic fallback disabled. Availability and quota are provider-dependent. The run status shows missing keys, exhausted quotas and failed model calls. Credentials stay in `.env` or the backend environment, never a `VITE_` variable.

To configure Google as the provider, set these values in `.env`.

```dotenv
MODEL_PROVIDER=google
GEMINI_API_KEY=your_key_here
LLM_MODEL=gemini-4-hydrogen
```

Verify model access, current pricing/data terms and quotas before using that alternative. Assessment and summary use separate supported reasoning settings (`ASSESSMENT_REASONING=high`, `SUMMARY_REASONING=low` by default). Model calls and provider-specific request details are kept in one module so models can be evaluated without rewriting the workflow. See [.env.example](.env.example).

`CURRENT_DATE` defaults to **4 November 2026**, the exercise’s assessment date.

## Review a matter

1. Select **New run**, search the supplied deal registry, choose a deal and enter a run title. Inspect the populated deal details, redlines, cover note and documents.
2. Start the run and follow its progress on Home. When processing finishes, the matter is ready for counsel review.
3. Open the review. Start with material findings and the recommended next step. Inspect each clause's original/proposed text, assessment, conditions and citations.
4. Open required sources and explicitly confirm clause assessments. Overrides require a reason and preserve the AI proposal. Each unchanged source document counts once per person across sections; citations still open at the relevant passage.
5. Complete user review to download Excel or submit exceptions to the named roles. The workbook lists outstanding sign-offs.
6. Use the simulated General Counsel identity to accept, decline or return its assigned terms. Other playbook roles are simulated through the API; the login screen offers Commercial Counsel and General Counsel. Decisions apply to that version; relevant changes invalidate review/sign-off state. The timeline records user and automated actions.

Original files remain accessible throughout. Scanned evidence is labelled OCR-derived and should be checked against the original image. Missing material evidence prevents clearance even when its absence has been acknowledged.

The prototype runs locally with simulated identities. Counsel handles external communications.

## Use other similar files

The same review engine processes demo records and external JSON manifests under the configured MSA and playbook. The manifest uses the single-matter shape documented in [dataset conventions](docs/dataset.md); document filenames are relative to `--input-root`.

```bash
.venv/bin/python -m backend.app.cli extract \
  --manifest /path/to/matter.json \
  --input-root /path/to/source-directory \
  --output var/extracted-matter.json

.venv/bin/python -m backend.app.cli review \
  --manifest /path/to/matter.json \
  --input-root /path/to/source-directory \
  --output var/review-result.json \
  --title "New merchant review"
```

`extract` needs no model key. `review` uses the configured provider. Use `--matter-id` to select a record from an array manifest; `--current-date`, `--baseline`, `--playbook` and `--state-dir` configure the assessment context and local storage. Unknown or unavailable evidence is reported explicitly.

A document may specify `"role": "markup"` or `"role": "supporting"`. Designate historical Word documents as supporting so their revisions do not replace current amendments. For compatibility with the supplied pack, a DOCX without an explicit role is treated as current markup when it contains tracked changes. Multiple conflicting markup versions require review. The extractor flags unsupported Word revision structures.

The supported scope is new similarly structured matters under this contract policy. Review policy checks and escalation routes before using a different contract or playbook.

## Verify and understand the code

```bash
.venv/bin/python -m pytest -q
npm --prefix frontend run build
```

The default test suite checks software behaviour using synthetic fixtures and mocked model responses. Live assessment quality is still unverified.

- [Code map](docs/code-map.md): follow one run from input to export.
- [Future state](docs/discovery/future-state.md) and [design decisions](docs/decisions.md): intended workflow and rationale.
- [Dataset conventions](docs/dataset.md): supplied source conventions and schema.
- [Discovery inventory](docs/discovery/data-inventory.md): measured file sizes, page counts and matter coverage.

Generated state and models are under `var/`. Preserve that directory to retain review history across restarts. Private preparation files and credentials are excluded from version control and are not needed to run the project.

## Current limits

Counsel checks each proposal against the cited source and verifies OCR wording and numbers against the original. The app flags unsupported revisions, unreadable evidence and provider failures. Broader legal accuracy and time savings require further evaluation.

Production authentication, external integrations, general upload UI, deployment, revised agreement generation and an additional local decision model are outside v1.

The merchant search selects a deal from the eight supplied matter records, used as a mock deal registry. `data/input-buckets.json` groups supplied files by purpose. The manifest records their file formats.
