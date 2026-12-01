# Review evaluation

Run from the project root. The report has three sheets: **Summary**, **Results** and **Findings**.

The default run reads all eight entries in `matters.json`, their linked files in `data/`, `msa_standard.md` and `playbook.md`. It uses the application’s review engine with a separate database at `var/evaluation/review-runs.sqlite3`; it does not read the app’s saved runs from `var/reviews.sqlite3`. Each default run replaces its own database and local report. A new checkout can run it after normal setup with a configured OpenAI key and model access.

| Command | What it does |
| --- | --- |
| `.venv/bin/python evaluation/run.py` | Creates fresh AI reviews of the supplied matters, checks them and writes the report. Uses the configured OpenAI key. |
| `.venv/bin/python evaluation/run.py --report-only --input evaluation/results/results.json` | Builds Excel from the saved reference report. No model calls. |
| `.venv/bin/python evaluation/run.py --evaluator-only --input evaluation/results/results.json` | Repeats the source-support check on saved reviews. Uses the configured OpenAI key; does not regenerate the reviews. |

Outputs replace `var/evaluation/results.json` and `var/evaluation/evaluation.xlsx`. `--input` selects a saved JSON report; omit it to use the command's default report. Evaluation does not change reviews in the app, record counsel decisions or submit escalations.

## Reading the report

| Check | Meaning |
| --- | --- |
| AI review prepared | An AI assessment and deal summary are available. Counsel has not necessarily completed their review. |
| Changes found / reviewed | How many changes extraction found and how many received an assessment. |
| Citation checks passed | Checks the citation fields in the saved AI output: the source passage exists and its attached text matches. Repeated citations count. |
| Review checks passed | How many final reviews passed the app's checks for required fields, coverage, policy conditions and sign-off routes. |
| Review time (seconds) | Time to prepare the review, including retries. Uses existing local caches and excludes the separate source-support check and initial setup. |
| Source-support check completed | Whether the model returned a usable result for the explanations submitted. |
| Supported / Unsupported / Unclear | The checker's judgement of whether the cited evidence supports each explanation. |
| Explanations checked | Clause explanations, supporting observations, uncertainty notes, cover-note paragraphs and AI deal-summary sentences. |

**Results** includes every checked explanation and a Result filter. **Findings** contains Unsupported or Unclear explanations, unavailable checks and incomplete reviews. Corrected attempts remain in the JSON retry history; they do not add duplicate findings. Each row shows the explanation, reason and source documents with their page or section.

The source-support checker receives the cited passages and relevant Word/tracker comparison context. It uses the configured assessment model. Each AI summary sentence is checked against its own sources; counsel edits do not replace the original AI draft in this evaluation.

A matching citation does not prove the extraction is correct or the explanation is supported. The model check can also miss mistakes, especially because it uses the same model as assessment. These results do not establish legal accuracy or that every important issue was found. Qualified counsel review is still needed for that.
