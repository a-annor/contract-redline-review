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

`--warm-models` prepares the Docling PDF/image pipelines and verifies sample extraction. It downloads public layout/OCR models and reports the warm-up time separately from dependency setup. Without the flag, models download during the first extraction. Models, evidence caches and SQLite state live under ignored `var/`; initial setup depends on network and machine speed. A credential-free fresh source snapshot completed setup in **191.96 seconds (3 minutes 12 seconds)** on Python 3.11.11 / Node 24.22.3, including fresh dependency and extraction-model downloads. This measured a source snapshot rather than a git clone; timing is specific to that machine and network.

### Model configuration

The configured starting endpoint is OpenRouter's `openai/gpt-oss-120b:free`. It returned HTTP 404 during a synthetic-data availability check. Live evaluation is paused. An available endpoint must be explicitly selected before live review resumes; no replacement has been chosen. The configuration shape is:

```dotenv
MODEL_PROVIDER=openrouter
OPENROUTER_API_KEY=your_key_here
LLM_MODEL=openai/gpt-oss-120b:free
```

The backend requires an explicitly `:free` OpenRouter model and requests zero-priced providers with automatic fallback disabled. Availability and quota are provider-dependent. A missing key, exhausted quota or failed model call produces an explicit run status; it does not produce a fabricated review. Credentials stay in `.env` or the backend environment, never a `VITE_` variable.

Google is a manual alternative, not an automatic fallback:

```dotenv
MODEL_PROVIDER=google
GEMINI_API_KEY=your_key_here
LLM_MODEL=gemini-4-hydrogen
```

Verify model access, current pricing/data terms and quotas before using that alternative. Assessment and summary use separate supported reasoning settings (`ASSESSMENT_REASONING=high`, `SUMMARY_REASONING=low` by default). Model calls and provider-specific request details are kept in one module so models can be evaluated without rewriting the workflow. See [.env.example](.env.example).

The supplied exercise uses **4 November 2026** for contractual date reasoning. `CURRENT_DATE` defaults to that assessment date, rather than the computer's current date.

## Review a matter

1. Select **New run**, search the supplied deal registry, choose a deal and enter a run title. Inspect the populated deal details, redlines, cover note and documents.
2. Start review. Home displays actual processing progress. A completed AI run means ready for user review, not ready to sign.
3. Open the review. Start with material findings and the recommended next step. Inspect each clause's original/proposed text, assessment, conditions and citations.
4. Open required sources and explicitly confirm clause assessments. Overrides require a reason and preserve the AI proposal. Each unchanged source document counts once per person across sections; citations still open at the relevant passage.
5. Complete user review to download Excel or submit exceptions to the named roles. Excel labels pending sign-offs; it does not imply they have been granted.
6. Use the simulated General Counsel identity to accept, decline or return its assigned terms. Other playbook roles are simulated through the API; the login screen offers Commercial Counsel and General Counsel. Decisions apply to that version; relevant changes invalidate review/sign-off state. The timeline records user and automated actions.

Original files remain accessible throughout. Scanned evidence is labelled OCR-derived and should be checked against the original image. Missing material evidence prevents clearance even when its absence has been acknowledged.

This is a localhost prototype with **simulated identities**, not employee authentication or production access control. There are no automatic outbound emails or merchant communications.

## Use other similar files

The demo is an input loader, not an answer lookup. The same engine accepts a JSON manifest for another matter under the configured MSA/playbook. The manifest uses the single-matter shape documented in [dataset conventions](docs/dataset.md); document filenames are relative to `--input-root`.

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

A document may specify `"role": "markup"` or `"role": "supporting"`. Designate historical Word documents as supporting so their revisions do not replace current amendments. For compatibility with the supplied pack, a DOCX without an explicit role is treated as current markup when it contains tracked changes. Multiple conflicting markup versions require review. Unsupported Word revision structures are flagged rather than silently flattened.

The supported scope is new similarly structured matters under this contract policy. Unrelated contracts/playbooks need their policy checks and escalation routes reviewed; changing source paths alone does not establish equivalent legal coverage.

## Verify and understand the code

```bash
.venv/bin/python -m pytest -q
npm --prefix frontend run build
```

The default test suite uses synthetic fixtures and mocked model responses; it does not call a live generative model. Unit and regression tests check software behavior. Model-quality evaluation has not been completed; no valid live assessment has been scored.

- [Code map](docs/code-map.md): follow one run from input to export.
- [Future state](docs/discovery/future-state.md) and [design decisions](docs/decisions.md): intended workflow and rationale.
- [Dataset conventions](docs/dataset.md): supplied source conventions and schema.
- [Discovery inventory](docs/discovery/data-inventory.md): measured file sizes, page counts and matter coverage.

Generated state and models are under `var/`. Preserve that directory to retain review history across restarts. Private preparation files and credentials are excluded from version control and are not needed to run the project.

## Current limits

The tool proposes assessments for human review; source validity does not by itself prove semantic support. OCR may misread wording or numbers. Unknown revision formats, unreadable evidence and provider failures remain visible instead of becoming automatic acceptance. The eight synthetic matters support a prototype evaluation, not general legal accuracy or measured business savings.

Production authentication, external integrations, general upload UI, deployment, revised agreement generation and an additional local decision model are outside v1. See the evaluation report for executed results rather than treating planned functionality as demonstrated performance.

The merchant search selects a deal from the eight supplied matter records, used as a mock deal registry. `data/input-buckets.json` labels each supplied file as redlines, deal details, cover note, supporting or other; file format remains a separate field. These are input-organisation labels, not expected assessment answers. `Other` is a document bucket. Upload integration is deferred.
