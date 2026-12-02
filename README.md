# Verity

Intelligent contract review and negotiation support. Verity compares Word amendments with the negotiation playbook, cites supporting evidence and helps Commercial Counsel record a decision or request sign-off. The demo includes eight fictional matters.

> **Tested on Apple Silicon macOS. Windows is untested.**

## Run locally

Install **Git**, **Python 3.11** and **Node.js 24 LTS** with npm. These commands use Bash on macOS or Linux. The first installation needs internet access and several GB of free space for dependencies and document models. [Python downloads](https://www.python.org/downloads/) · [Node.js downloads](https://nodejs.org/en/download/).

Check the runtimes before installing:

```bash
python3.11 --version
node --version
npm --version
```

| Command | Expected output |
|---|---|
| `python3.11 --version` | `Python 3.11.x` |
| `node --version` | `v24.x.x` |
| `npm --version` | A version number, such as `11.x.x`; npm is included with Node.js. |

The `x` represents the installed patch version. If a command returns `command not found`, install that runtime or ensure its executable is available in your terminal before continuing.

Get the project and prepare it:

```bash
git clone --branch dev https://github.com/a-annor/contract-redline-review.git
cd contract-redline-review
REDLINE_PYTHON=python3.11 ./scripts/setup.sh --warm-models
```

If you already have the checkout, start at the setup command from its root directory.

Setup installs dependencies and prepares document processing and semantic retrieval. It creates .venv and .env, preserving any existing .env. No separate extraction commands or environment activation are needed.

Open the generated, git-ignored .env file in your editor and add your key for fresh AI reviews:

```dotenv
OPENAI_API_KEY=your_key_here
```

Keep the supplied model settings. You can leave the key blank to inspect the saved examples. Then start the app:

```bash
./scripts/start.sh
```

Wait for both services to start, then open [Verity](http://127.0.0.1:5173). The [API docs](http://127.0.0.1:8000/docs) run on port 8000. Keep the terminal open; Ctrl+C stops both services. For later sessions, run `./scripts/start.sh` again.

### Explore the saved reviews

1. Sign in as **Commercial Counsel** and open one of the eight saved reviews. Viewing these examples needs no API key or model calls.
2. Follow citations and inspect the assessments, history and deal summary.
3. Sign out and select **General Counsel** to inspect the assigned escalation and Overview.

The eight examples load automatically into a new local database. Restarts preserve changes. New runs, uploads and decisions stay in ignored var/.

### Run a fresh AI review

A fresh review needs the configured OpenAI API key, API billing and access to the models. The setup command above prepares document processing; there is no additional command to run.

1. Sign in as **Commercial Counsel**, select **New run**, choose a merchant and continue.
2. Upload that merchant’s tracked-changes DOCX under **Markup**. Add any related evidence under **Supporting documents**, then select **Start review**. The supplied files are in the data/ folder, named by matter and merchant.
3. Follow progress in the run. When ready, inspect the assessments and citations, open the required documents, confirm each clause or record and confirm an override, then accept or edit the deal summary and save the review.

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
| `python3.11` is not found | Install Python 3.11, or set `REDLINE_PYTHON` to its executable path when running setup. |
| Package or model download fails | Check internet access and available disk space, then rerun setup or model warm-up. Existing credentials are preserved. |
| Port 8000 or 5173 is already in use | Stop the previous Verity terminal with Ctrl+C before restarting. |
| A new review cannot reach the model | Check the local key, API billing and access to the configured models. Inspect Processing for the recorded failure; saved examples remain available. |

## Further information

[Architecture](docs/code-map.md) · [Workflow](docs/discovery/future-state.md) · [Design decisions](docs/decisions.md) · [Dataset](docs/dataset.md)

Verity uses simulated identities.

An inconclusive assessment keeps its evidence available. Counsel can record Counter, Escalate or Reject with a mandatory comment after opening the required documents. Escalation requires an identified playbook route. If the AI review stops after extraction, **Review manually** opens this same flow; any previous AI draft is retained.
