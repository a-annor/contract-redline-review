# Design decisions

Agreed choices and their main tradeoffs. Proposed choices still need agreement. See the [future state](discovery/future-state.md) for detail.

| ID | Date | Status | Design choice | Why | Alternatives | Tradeoffs |
|---|---|---|---|---|---|---|
| D-001 | 2026-11-28 | accepted | Three reusable skills: document intelligence, assessment and Sales summary. | Test and reuse each task independently. | One combined pipeline; autonomous agents. | Workflow code owns retries, saved state and human controls. |
| D-002 | 2026-11-28 | accepted | Use free model endpoints with no paid fallback. | Keep prototype costs controlled. | Paid APIs; local models. | Free quotas can interrupt reviews. |
| D-003 | 2026-11-28 | accepted | Start with OpenRouter GPT-OSS-120B free, with more reasoning for assessment than summaries. | Try stronger assessment within the available budget. | Google; another free endpoint; local models. | The endpoint returned 404; live testing is paused pending a model choice. |
| D-004 | 2026-11-28 | accepted | Search supplied deals as a mock registry; add uploads later. | Build the review flow first. | Build uploads immediately. | Demonstrates the interaction without a live CRM connection. |
| D-005 | 2026-11-28 | accepted | Read Word revisions directly; use Docling for PDFs and images. | Preserve amendments and source locations. | Convert everything to PDF first. | Unsupported revisions and OCR errors need explicit handling. |
| D-006 | 2026-11-28 | accepted | Require source openings and explicit clause confirmation. | Make evidence review part of the workflow. | Confirmation alone; reopening every citation. | Users confirm their assessment separately from opening the source. |
| D-007 | 2026-11-28 | accepted | Route exceptions to playbook roles, including joint sign-offs. | Keep decisions with the authorised roles. | One generic reviewer. | Prototype identities are simulated; decisions apply only to submitted terms. |
| D-008 | 2026-11-28 | accepted | Allow reviewed Excel export before escalation decisions finish. | Support negotiation and escalation handover. | Export only after all sign-offs. | The workbook must show outstanding decisions. |
| D-009 | 2026-11-28 | accepted | Keep model configuration and calls in one Python module. | Make model changes straightforward. | Scattered calls; an adapter framework. | Switching providers may require a small code change and reevaluation. |
| D-010 | 2026-11-28 | proposed | Explore Kev as an optional local evidence checker. | Compare an alternative without API fees. | No extra checker; Laya; OpenJev. | Hardware needs and accuracy are unverified; excluded from v1. |
| D-011 | 2026-11-28 | accepted | Use a top header, fixed deal details and separate History and Processing tabs. | Keep the review focused and actions traceable. | Sidebar; deal details hidden in a tab. | Role selection stays on login; escalations stay within the matter. |
| D-012 | 2026-11-28 | accepted | Use one matter status and one ordered filter. | Keep progress understandable. | Separate processing and matter filters. | Signing requires a separate clearance check. |
| D-013 | 2026-11-28 | accepted | Archive runs reversibly, separate from review status. | Clear the queue without losing history. | Delete runs; an Archived review status. | Archiving does not stop processing. |
| D-014 | 2026-11-28 | accepted | Give GC an Overview of workload, decisions, classifications and turnaround. | Show bottlenecks and negotiation patterns. | Worklists alone; daily counts. | Current queues and historical trends use different time boundaries. |
| D-015 | 2026-11-28 | accepted | Use the document icon and a central black, white and Checkout-blue theme. | Keep branding and readability consistent. | The earlier green palette; scattered styles. | Chart colours can vary; interface colours and typography stay shared. |
| D-016 | 2026-11-28 | accepted | Identify prefilled deal details with a From deal registry source link. | Explain their origin without citing every field. | Per-field citations; manual entry. | Source details remain available in the engine and workbook. |
| D-017 | 2026-11-29 | accepted | Group each reviewer's escalation list by submission. | One request can cover several clauses. | A row for every clause; the counsel matter queue. | Clauses keep separate decisions; pending requests show Needs review and mixed outcomes remain visible. |
