# Verity

Intelligent contract review and negotiation support. Verity compares Word amendments with the negotiation playbook, cites supporting evidence and helps Commercial Counsel record a decision or request sign-off. The demo includes eight fictional matters.

## Run locally

Use **Python 3.11** and **Node.js 24 LTS** with npm. The first setup needs internet access for dependencies and extraction models.

Run these commands from the repository root.

```bash
REDLINE_PYTHON=python3.11 ./scripts/setup.sh --warm-models
# Add OPENAI_API_KEY to .env in your editor.
./scripts/start.sh
```

Setup creates `.venv` and `.env`, installs dependencies, and warms the local tokenizer, OCR and retrieval models. Later starts reuse downloaded files. Existing `.env` files are preserved. See [Python downloads](https://www.python.org/downloads/) and [Node.js downloads](https://nodejs.org/en/download/).

Open [Verity](http://127.0.0.1:5173). The [API docs](http://127.0.0.1:8000/docs) run on port 8000. Press Ctrl+C to stop both services.

### Try a demo review

1. Sign in as **Commercial Counsel**. Select **New run**, choose a merchant, enter a title and select **Use demo documents**.
2. Open the run when it is **Ready for review**. Follow the citations, confirm or override the clause assessments, and review the matter decision and draft deal summary.
3. Select **Save review** to record your decision and submit any escalations. Switch to **General Counsel** to review assigned exceptions.

For your own files, choose **Continue** instead of using demo documents. Upload one Word document with tracked changes and optionally add supporting PDFs, Word files or images.

### Model settings

Verity calls the OpenAI Responses API directly. Set `OPENAI_API_KEY` in the ignored `.env` file. Assessment and attachment checks use `gpt-6.2-sol`; deal summaries use `gpt-6.1-terra`. Both use medium reasoning. Model names and reasoning settings are configurable in [.env.example](.env.example).

Selected contract evidence and deal facts are sent to OpenAI. Responses use strict JSON schemas with server-side response storage disabled. Verity checks citations and playbook conditions locally. Processing history records the model and reported token usage.

### Optional input budget

No token settings are required for the supplied matters. The assessment requests in the two live OpenAI tests used about 10,000–11,000 input tokens, within the default **100,000 estimated-token input budget**.

To change that budget for larger files or a different model, uncomment `ASSESSMENT_INPUT_TOKEN_BUDGET=100000` in your ignored `.env` file and set a positive whole number. If your existing `.env` has no such line, add it. It is the maximum estimated input for one assessment request, including instructions, selected evidence and response schema. The provider sets its own context window, quota and billing limits.

If a matter exceeds the budget, Verity splits it into related clause groups. Required attachment review can be split into sections if a connected group still cannot fit. A local tokenizer estimates size before sending. OpenAI usage supplies the actual count afterward. Smaller budgets can create more calls, repeat shared context and increase latency or cost.

Early Google AI Studio trials encountered tight token quotas and service overload. Those trials motivated smaller requests, local pacing and reusable checked batches. The current implementation keeps one input budget and bounded retries that respect provider timing. A busy service can still fail even when a request is within budget.

## Run tests

```bash
.venv/bin/python -m pytest tests evaluation -q
node --test frontend/src/*.test.mjs
npm --prefix frontend run build
```

The automated tests exercise extraction, citations, policy and review controls using fixtures and mocked model responses.

## Use a matter manifest

The CLI uses the same engine as the app. Use `extract` to check the evidence and `review` to generate a model assessment. Filenames in the manifest resolve from `--input-root`. [Manifest format](docs/dataset.md)

```bash
.venv/bin/python -m backend.app.cli review \
  --manifest /path/to/matter.json \
  --input-root /path/to/source-directory \
  --output var/review-result.json
```

Run the CLI with `--help` for options for an alternate playbook, baseline, assessment date or state directory.

## Project reference

- [Code map](docs/code-map.md) for the extraction, assessment, summary and review flows
- [Workflow](docs/discovery/future-state.md) and [design decisions](docs/decisions.md)
- [Dataset inventory](docs/discovery/data-inventory.md) and [design guidelines](DESIGN.md)
- [Evaluation checks](evaluation/README.md) for coverage, citation records and model-judged source support

Verity uses simulated identities. The app keeps uploads, model caches and SQLite run history under `var/`.

If the AI assessment fails, documents and any available draft are saved. Completing a review without a usable AI assessment is not yet supported.
