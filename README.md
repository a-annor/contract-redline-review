# Verity

Intelligent contract review and negotiation support. Verity compares Word amendments with the negotiation playbook, cites supporting evidence and helps Commercial Counsel record a decision or request sign-off. The demo includes eight fictional matters.

> **Tested on Apple Silicon macOS. Windows is untested.**

## Run locally

Install **Git**, **Python 3.11** and **Node.js 24 LTS** with npm. Then run these commands in Terminal.

```bash
git clone --branch dev https://github.com/a-annor/contract-redline-review.git
cd contract-redline-review
REDLINE_PYTHON=python3.11 ./scripts/setup.sh && ./scripts/start.sh
```

Already cloned? Run the last line from the project folder. `setup.sh` installs the Python and frontend requirements and creates `.env` if needed. `start.sh` launches Verity after setup succeeds.

When startup finishes, open [http://127.0.0.1:5173](http://127.0.0.1:5173) in your browser. Keep Terminal open and press `Ctrl+C` when you’re done. For later sessions, run `./scripts/start.sh` on its own. [API docs](http://127.0.0.1:8000/docs).

### Open a saved review

1. Sign in as **Commercial Counsel** and select a saved review on the **Matters** page. This uses no API key.
2. Follow citations and inspect the assessments, history and deal summary.
3. Sign out and select **General Counsel** to inspect the assigned escalation and Overview.

The eight examples load automatically into a new local database. Restarts preserve changes. New runs, uploads and decisions stay in ignored var/.

### Run a fresh AI review

A fresh review needs an OpenAI API key, API billing and access to the configured models. Before your first fresh review, use this setup command from the project folder to download the document processing and retrieval models. You can use it at initial setup or rerun setup with it later.

```bash
REDLINE_PYTHON=python3.11 ./scripts/setup.sh --warm-models
```

Open `.env` in a text editor and paste your key after `OPENAI_API_KEY=`. Start Verity as above if it is closed, then run the review in your browser.

1. Sign in as **Commercial Counsel**, select **New run**, and choose a merchant such as **Velora Travel Group B.V.**
2. Upload the merchant’s tracked-changes Word document under **Markup**. For Velora, use [M-002_Velora_MSA_markup.docx](data/M-002_Velora_MSA_markup.docx). You can also add the provider terms PDF and the email screenshot for matter `M-002` from `data/` under **Supporting documents**.
3. Select **Start review**. When the review is ready, inspect the assessments and citations, open the required documents and confirm each clause or record an override. Accept or edit the deal summary and save the review.

Deal facts and the associated merchant cover note come from the selected registry record. The new-run UI requires one tracked-changes DOCX and accepts optional supporting PDFs, DOCX files, PNGs or JPEGs. One supplied matter has no Word markup and remains available as a saved review.

### Model settings

Verity calls the OpenAI Responses API directly. The large model, `gpt-6.2-sol`, handles assessments, attachment checks and source-support evaluation. The small model, `gpt-6.1-terra`, drafts deal summaries. Both use medium reasoning. Model names and reasoning settings are configurable in [.env.example](.env.example); evaluation reuses the large-model settings and needs no separate key.

Fresh reviews send selected contract evidence and deal facts to OpenAI. Processing history records calls and token usage. The optional input budget in .env.example needs no change for the supplied matters.

## Run tests

```bash
.venv/bin/python -m pytest tests evaluation -q
node --test frontend/src/*.test.mjs
npm --prefix frontend run build
```

The automated tests exercise extraction, citations, policy and review controls using fixtures and mocked model responses.

## Run evaluation

To generate fresh reviews and an evaluation workbook for all eight supplied matters:

```bash
.venv/bin/python evaluation/run.py
```

This uses the configured API key and replaces `var/evaluation/results.json` and `var/evaluation/evaluation.xlsx`. It uses a separate evaluation database and leaves the app’s runs unchanged. To rebuild Excel without model calls, use `.venv/bin/python evaluation/run.py --report-only --input evaluation/results/results.json`. See the [evaluation guide](evaluation/README.md) for what each check means.

## Setup troubleshooting

| Symptom | What to check |
|---|---|
| `Run ./scripts/setup.sh first.` | Run the first-launch command above from the same project folder. |
| `python3.11` is not found | Install Python 3.11, or set `REDLINE_PYTHON` to its executable path when running setup. |
| `npm` is not found | Install Node.js with npm and reopen Terminal so it can find both commands. |
| Package or model download fails | Check internet access and available disk space, then rerun setup or model warm-up. Existing credentials are preserved. |
| Port 8000 or 5173 is already in use | Stop the previous Verity terminal with Ctrl+C before restarting. |
| A new review cannot reach the model | Check the local key, API billing and access to the configured models. Inspect Processing for the recorded failure; saved examples remain available. |

## Further information

[Architecture](docs/code-map.md) · [Workflow](docs/discovery/future-state.md) · [Design decisions](docs/decisions.md) · [Dataset](docs/dataset.md)

Verity uses simulated identities.

An inconclusive assessment keeps its evidence available. Counsel can record Counter, Escalate or Reject with a mandatory comment after opening the required documents. Escalation requires an identified playbook route. If the AI review stops after extraction, **Review manually** opens this same flow; any previous AI draft is retained.
