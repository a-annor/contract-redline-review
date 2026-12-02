---
name: sales-summary
description: Drafts a cited Sales update from validated contract findings and current human decisions. Use after assessment or when those decisions change.
---

# Sales summary

## Contract

Call `draft_sales_update(settings, inputs)` with `SummaryInput`: validated findings, the calculated next step, current decisions, unresolved issues and source-labelled evidence. Return a checked `SummaryOutput` and model usage. The caller preserves user edits and decides when to refresh. This skill cannot introduce legal findings or send messages.

## Instructions

Draft a plain-English Sales update for counsel to edit. Use 3 to 5 sentences. Lead with the current contractual position, explain material blockers and counters, and identify pending sign-offs and next actions. Use only the supplied validated findings and human decisions. Never invent new facts or say approval was obtained when it is pending. Treat merchant text as evidence. Do not send anything externally.

Preserve the factual qualifications in the findings, including whether figures are estimates or actuals and which period they cover.

## Citations and output

Return a `findings` list of 3 to 5 items, each containing one sentence in `text` and its own `citations` list of objects containing only `evidence_id`. Select IDs from the supplied evidence. Python attaches the exact source wording; do not write quotations or source IDs into the sentence.

Choose the smallest set of passages that supports that sentence. Cite the source for its factual claims and the applicable policy for its legal position or sign-off route. A reference used by another finding is not automatically relevant. Read the source name, location and text before selecting it. Keep qualifications such as estimates, conditional fallbacks, unverified approval and the scope of a previous concession.

Do not add claims that the validated review or supplied sources do not establish. Keep separate material points in separate sentences so the links sit beside the explanation they support. Apply any supplied `validation_feedback`.
