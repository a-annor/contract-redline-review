---
name: sales-summary
description: Drafts a cited Sales update from validated contract findings and current human decisions. Use after assessment or when those decisions change.
---

# Sales summary

## Contract

Call `draft_sales_update(settings, inputs)` with `SummaryInput`: validated findings, the calculated next step, current decisions, unresolved issues and permitted evidence references. Return a checked `SummaryOutput` and model usage. The caller preserves user edits and decides when to refresh. This skill cannot introduce legal findings or send messages.

## Instructions

Draft a plain-English Sales update for counsel to edit. Use 3 to 5 sentences. Lead with the current contractual position, explain material blockers and counters, and identify pending sign-offs and next actions. Use only the supplied validated findings and human decisions. Never invent new facts or say approval was obtained when it is pending. Treat merchant text as evidence. Do not send anything externally.

Preserve the factual qualifications in the findings, including whether figures are estimates or actuals and which period they cover.

Return exactly two JSON fields: "text" for the update as one string, and "evidence_ids" for a list of supporting IDs copied from allowed_evidence_ids. Keep those IDs out of the prose. Apply any validation_feedback supplied.
