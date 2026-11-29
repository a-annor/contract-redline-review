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

**Validation status:** extraction, retrieval and workflow checks pass. A live Gemma draft returned through Google AI Studio and failed citation and role validation. Later attempts were blocked by provider errors or quota.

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

`--warm-models` prepares Docling and downloads the local BGE Small English embeddings and Gemma tokenizer. If the embedding weights are unavailable, retrieval uses direct links and document context. Without the tokenizer, preflight token counts use an estimate. Models, evidence caches and SQLite state live under ignored `var/`.

### Model configuration

Google AI Studio uses Gemma 4 31B for clause assessment and Gemma 4 26B A4B for the deal summary. Add the key to your local `.env`.

```dotenv
MODEL_PROVIDER=google
LLM_MODEL=gemma-4-31b-it
GEMINI_API_KEY=your_key_here
```

Use a [Google AI Studio API key](https://aistudio.google.com/api-keys) from a free-tier project and check its [active rate limits](https://aistudio.google.com/rate-limit). Google lists [Gemma 4 input and output as free](https://aistudio.google.com/docs/pricing#gemma-4). Verity validates the reply locally and uses thinking for assessments by default. Keep credentials in `.env` or the backend environment.

To use the same Gemma 4 31B model through OpenRouter, change these values in `.env` and use **Retry review**.

```dotenv
MODEL_PROVIDER=openrouter
LLM_MODEL=google/gemma-4-31b-it:free
OPENROUTER_API_KEY=your_key_here
```

Verity requires an explicitly `:free` OpenRouter model and requests zero-priced providers. Each model task allows up to three calls for temporary failures, with one correction for an invalid response. Verity respects provider retry times. See [.env.example](.env.example).

Set `SUMMARY_MODEL` to override the deal summary model for the selected provider. The assessment returns passage IDs. Verity attaches the stored source text and checks the selected evidence and policy references.

Verity counts the instructions, evidence and response schema locally before generation. Set `ASSESSMENT_INPUT_TOKEN_BUDGET` to split oversized reviews into groups of related clauses. Set `ASSESSMENT_INPUT_TOKENS_PER_MINUTE` to pace requests and retries for the assessment model in this process. Use the allowance shown for your project in AI Studio. The provider can also count requests from other apps or processes. Verity logs reported quota categories and validates the complete review before making it available.

`CURRENT_DATE` defaults to **4 November 2026**, the exercise’s assessment date.

## Review a matter

1. Select **New run**, choose a deal and enter a run title. Select **Continue** to upload files or **Use demo documents** to load the supplied redlines, cover note and linked files.
2. On **Upload documents**, drop or choose one tracked-changes DOCX under **Markup**. You can also attach supporting PDFs, DOCX files, PNGs or JPEGs. Deal details come from the registry. Start the review and follow its progress on Home.
   The queue shows **Processing** while Verity works, **Ready for review** when the assessment is available, and **In progress** once Commercial Counsel opens it for review.
3. Open the review. Start with material findings and the recommended next step. Inspect each clause's original/proposed text, assessment, conditions and citations.
4. Open required sources and confirm clause assessments. Overrides require a reason. Each unchanged source document counts once per person. On completion, record the next action and one reason for the matter.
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

The test suite checks software behaviour using synthetic fixtures and mocked model responses. Local extraction processed all 20 supplied files and found 49 amendments across eight matters. The offline retrieval check found all amendments and selected all 56 expected matter-by-rule pairs. PDF passages retain their original page numbers.

Gemma 4 31B through OpenRouter hit the shared provider limit on the synthetic Velora matter, including with the smaller retrieved context.

Direct Google AI Studio returned a draft assessment for Velora using 15,017 input tokens. Validation flagged policy citations and role codes. The correction and later attempts were limited by Google’s input-token quota and service availability. The extracted amendments and evidence remain available for retry.

After switching to passage IDs, Velora’s direct Google attempt stopped on 503 and 429 responses, and OpenRouter rate-limited the fallback. Neither returned a new assessment. The separate lighter-model check was also blocked by the providers. Local tests verify that selected passages are copied exactly and unknown IDs are rejected.

- [Code map](docs/code-map.md): follow one run from input to export.
- [Future state](docs/discovery/future-state.md) and [design decisions](docs/decisions.md): intended workflow and rationale.
- [Developer design preferences](DESIGN.md): interface styling, copy and interaction preferences.
- [Dataset conventions](docs/dataset.md): supplied source conventions and schema.
- [Discovery inventory](docs/discovery/data-inventory.md): measured file sizes, page counts and matter coverage.

Generated state and models are under `var/`. Preserve that directory to retain review history across restarts. Private preparation files and credentials are excluded from version control and are not needed to run the project.

## Current limits

Verity reads the saved text directly from a clean DOCX. A scanned signed agreement needs local OCR, which can misread a number or miss a qualifier. Verity links back to the original page so counsel can verify the wording and check whether the prior agreement applies to this deal. The markup upload separately requires tracked text edits so Word’s recorded insertions and deletions can establish the proposed changes.

Counsel confirms each assessment against its sources. The app flags unsupported revisions, unreadable evidence and provider failures. Broader legal accuracy and time savings require further evaluation.

Production authentication, external integrations, deployment, revised agreement generation and an additional local decision model are outside v1.

Uploads allow one current markup and up to five supporting files, with a 10 MB limit per file and 30 MB total. Saved originals live under `var/uploads/` with their review. Starting a review can send extracted source text to the configured model provider.

The merchant search selects a deal from the eight supplied matter records, used as a mock deal registry. `data/input-buckets.json` groups supplied files by purpose. The manifest records their file formats.
