# Local evaluation

Run from the project root with the configured OpenAI key:

```sh
.venv/bin/python evaluation/run.py
```

This reviews the supplied matters, checks each draft and runs a separate source-support judgement. It uses the normal application skills and retry limits.

The output is `var/evaluation/results.json`. Each invocation replaces the previous report. Application runs in `var/reviews.sqlite3` are unchanged; evaluation uses its own database and shares the extraction cache. The command makes additional OpenAI requests using the configured assessment model.

The report contains:

| Field | Use |
| --- | --- |
| `checks` | Amendment coverage, source-reference checks, policy validation and extraction gaps for each matter. |
| `grounding` | Each evaluated explanation, its sources, the model's judgement and reason. |
| `events` | Model usage and validation attempts, including corrections. |
| `run` | The generated review and extracted evidence used for the checks. |

Source-reference checks establish that an ID exists and its attached excerpt matches the stored extraction. They do not establish that the extraction is correct or that the cited text supports the explanation. The separate model judgement addresses source support, using each explanation's declared citations. It cannot establish that all important risks were found. The same model is used for review and judging, so shared mistakes remain possible. Legal accuracy remains **not independently assessed** until a qualified reviewer checks it.

Each AI deal-summary sentence is checked against its own citations, just like a cover-note paragraph or supporting observation. Its attached source text is included in the code checks. The summary’s combined reference list is not counted again. Older saved summaries without sentence-level citations are judged as one item; their code check can only confirm that the source IDs exist. Edited counsel summaries are not substituted for the original AI draft.

The JSON retains supported, unsupported and unclear judgements, their inputs and usage. A failed or unavailable evaluation has an `error` and no verdicts; it is not a pass. Timings use warm local caches and exclude initial installation and model downloads.

The evaluator also receives saved Word-change passages, supplied tracker entries, extraction warnings and the code's comparison notes for every matter. It verifies claims about tracker discrepancies against those inputs. The notes are observations to check, not expected verdicts. Other claims still need their own supporting citations.

To rerun only the source-support check on saved reviews:

```sh
.venv/bin/python evaluation/run.py --evaluator-only
```

This leaves extraction, assessments, deal summaries, original run timings and code-check results unchanged.

The evaluator reads saved evidence and review outputs. It does not record counsel decisions, submit escalations or send messages.

Local bookkeeping tests:

```sh
.venv/bin/python -m pytest evaluation/test_runner.py -q
```

Generated reports and databases stay in the git-ignored `var/` directory.
