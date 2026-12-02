# Review evaluation

Run from the project root after [setup](../README.md#run-locally).

| Goal | Command | Model access |
|---|---|---|
| Create and evaluate fresh AI reviews for all eight supplied matters | `.venv/bin/python evaluation/run.py` | Uses the configured OpenAI key for review generation and source support. |
| Recheck source support on the saved reference reviews | `.venv/bin/python evaluation/run.py --evaluator-only --input evaluation/results/results.json` | Uses the configured OpenAI key for the source-support check. Reuses the existing AI reviews. |
| Rebuild Excel from the saved reference results | `.venv/bin/python evaluation/run.py --report-only --input evaluation/results/results.json` | Works without a key or model calls. |

The runner writes `var/evaluation/results.json` and `var/evaluation/evaluation.xlsx`. The default run replaces its own review database in the same folder. The app's reviews and counsel decisions live separately. For either saved-results mode, omitting `--input` uses the local results if present, otherwise the checked-in reference.

[Reference Excel workbook](results/evaluation.xlsx) · [Matching JSON](results/results.json)

## What the checks mean

Python checks amendment coverage, required fields, policy conditions and sign-off routes. For citation integrity it verifies that each reference points to an available source passage and that the stored excerpt matches. Repeated references count.

A separate call to the configured assessment model checks whether the cited evidence supports each explanation. It reviews the short recommendation reason, fuller clause reasoning, cross-document findings, uncertainty and original AI summary sentences. The check receives the relevant Word and tracker comparison context where applicable. Its response schema restricts verdict citations to supplied IDs when they fit. Python always validates the IDs allowed for each item.

**Supported**, **Unsupported** and **Unclear** are the checker's judgements about the evidence for the item. **Not evaluated** means the checker could not return a usable verdict. Independent counsel review is needed to measure legal accuracy and missed material issues.

## Reading the workbook

| Sheet | What to look for |
|---|---|
| **Summary** | Completed AI reviews, amendments assessed, cited reasons, citation and policy checks, source-support totals and review time. Review time uses existing caches, includes retries and excludes setup and the separate source-support check. |
| **Results** | Each submitted item, its verdict and reason, and the source documents and locations. If the item is unscored, the sheet shows the citations supplied to the checker. |
| **Findings** | Unsupported and Unclear items, unavailable checks and incomplete reviews. Retry history stays in the JSON. |
