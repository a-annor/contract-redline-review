# Discovery | Future-state Commercial Legal redline review

The tool prepares a cited assessment of the merchant's actual amendments. The user verifies evidence, confirms or overrides recommendations, and escalates exceptions to the roles required by the playbook.

The prototype runs the three skills in a fixed workflow. The [decision log](../decisions.md) distinguishes accepted design choices from proposals. The [as-is process](as-is-process.md) provides the business baseline. See the [dataset conventions](../dataset.md), [standard MSA](../../msa_standard.md) and [playbook](../../playbook.md) for input structure, contract wording and negotiation rules.

## 1. New run and inputs

Login offers Jane Doe (Commercial Counsel) or Alex Morgan (General Counsel) using a centred, underlined profile switch below Sign in. The app header shows the selected person and Sign out. Commercial Counsel’s matter filter lists Processing, Ready for review, In progress, Escalated, Negotiated, Signed and Failed; Returned appears only for historical records. Its three queue counts are Ready for review, In progress and In escalation review. A submitted matter stays Escalated until counsel records the signature or a reviewer declines the terms. Declined matters move to In progress, with the reviewer’s comment in Escalations. Signed reviews are read-only. Detailed stages appear in Processing. Archiving preserves status and audit history. The Review tab ends with the deal summary and Save review.

**New run** opens a popup for selecting a deal and naming the run; the default title is the merchant name. **Continue** opens **Upload documents**, where counsel drops or chooses one tracked-changes DOCX under **Markup** and can add supporting PDFs, DOCX files, PNGs or JPEGs. The **From deal registry** note in the review opens the deal source. A fresh database imports the eight recorded reviews from `demo/reviews.json` once; later user actions and runs stay local.

Commercial Counsel Home provides **New run** and existing merchant runs. The **In escalation review** count covers escalated matters with outstanding reviewer decisions. General Counsel Home provides **Needs review, Accepted and Declined** counts and matching filters, plus an **Overview** button; historical Returned records add their own category when present. Rows group that person’s clause decisions by escalation submission. A request can contain several clauses; opening it shows the submitted clauses with links to their assessments. Personal counts and filters count requests, while each clause retains its own decision. Pending decisions keep a request in Needs review; completed requests show declined outcomes before acceptance, while historical returns remain readable. Previous terms remain identified. Open a matter to view its escalations. Deal details from the supplied matter remain visible above the clause review; missing optional metadata is omitted. Document references are grouped into **Uploaded documents** and **Standard documents**, with Deal registry, Negotiation playbook and Standard MSA in the latter. Document extraction results use Completed or Failed; missing and partial evidence remains visible. Review history records the version affected by each action. **History** records user actions, while **Processing** records extraction, model calls, validation, failures and retries. After processing completes, counsel reviews the findings.

| Field / section | Initial build | Later integration |
|---|---|---|
| Run title | User enters a title. | Same. |
| Merchant | Search the mock deal registry and select a deal to populate the sections below. | Connect the same selection flow to a deal database. |
| Deal details | Load the selected matter's structured metadata. | Populate from the connected deal record. |
| Redlines | Require one tracked-changes DOCX for uploaded reviews. Demo reviews use supplied markup or structured redlines. | Connect the current markup from a document management system. |
| Cover note | Use the selected intake record's associated merchant counsel note for saved and uploaded reviews. | Connect the note associated with the selected draft. |
| Supporting documents | Accept optional files on the upload page and show linked sources for demo reviews. | Connect files from a document management system. |

Demo records and external manifests use the same extraction and assessment pipeline. The run status shows provider failures. File categories organise inputs. The playbook governs evidence authority.

### Leadership overview

General Counsel opens **Overview** where Commercial Counsel sees **New run**. The personal worklist contains assigned current requests and that person’s recorded decisions. The portfolio dashboard shows Completed reviews, Waiting decisions, Escalated matters and Average turnaround.

| Section | Information and calculation |
|---|---|
| Workload | Current matter status, Completed reviews and Escalated matters follow the selected sign-off area. Failed and archived runs are excluded from current counts. Weekly lines show recorded matter creation, completed review and signature. |
| Escalation decisions | A bar chart shows Needs review, Accepted and Declined for current submitted terms, once per clause and required role; historical Returned outcomes appear when present. The Waiting decisions KPI uses the same Needs review count. Exclude stale packets and archived matters; filter by the exact owner role. Like current matter status, these counts remain visible regardless of the selected historical period. Personal decision lists remain on Home. |
| Amendment classifications | Weekly lines for the playbook’s four classifications: Within standard, Within fallback, Outside playbook and Non-negotiable. Count each matter/clause once under its initial classification at its first dated prepared review. Missing or conflicting classification snapshots are omitted and reported in the API. |
| Turnaround | One **Average turnaround** KPI: arithmetic mean of run creation to first completed user review. Show the elapsed time, or `-` when no completed sample exists. The API retains sample counts and excludes invalid timestamps. |

Sign-off area lists All areas, Not assigned and the playbook’s escalation roles. Current counts use active submissions. Historical workload and turnaround include matters submitted to the selected role, and the classification trend includes clauses they received. Not assigned shows matters without an active request in current counts and matters with no submissions in historical metrics. The period filter applies to historical trends and turnaround. Archived work remains in historical activity but leaves the current workload. Trend charts use UTC Monday-to-Sunday weeks, and partial weeks include only events inside the selected period.

## 2. Future-state workflow

```mermaid
flowchart TD
    existing["Open a recorded review"] --> review["Counsel checks sources and confirms or overrides clause decisions"]
    newRun["New run: select merchant and name the run"] --> upload["Upload tracked DOCX markup and optional supporting files"]
    upload --> start["Start review"]
    start --> extract["Read deal facts and cover note; parse Word revisions and extract PDF/image text"]
    extract --> reconcile["Reconcile actual amendments with the supplied tracker; retain extraction gaps"]
    reconcile --> retrieve["Retrieve affected and related clauses, applicable playbook rules and supporting passages"]
    retrieve --> assess["LLM assesses amendments and cross-document effects using the supplied context"]
    assess --> validate{"Coverage, citations and policy checks pass?"}
    validate -->|"One correction with feedback"| assess
    validate -->|"Unresolved failure"| blocked["Preserve evidence and available draft; offer retry or manual review"]
    blocked --> manual["Inconclusive: counsel records a decision and comment after checking evidence"]
    manual --> review
    validate -->|"Yes"| prepare["Python derives next step; LLM drafts the deal summary"]
    prepare --> review
    review --> position["Recheck overrides; derive next step and outstanding sign-off roles"]
    position --> summary["Counsel accepts or edits the deal summary"]
    summary --> gate{"Required documents opened, clauses confirmed and summary current?"}
    gate -->|"No"| review
    gate -->|"Yes"| save["Confirm Save review"]
    save --> next{"Derived next step"}
    next -->|"Ready to sign or Negotiate"| handoff["Counsel communicates readiness or counter-positions"]
    next -->|"Escalate"| submit["Submit frozen terms and counsel comments to named roles"]
    submit --> decision["Decision owners approve or decline with a comment"]
    decision --> outcome{"Declined terms?"}
    outcome -->|"Yes"| review
    outcome -->|"No"| reconcileSummary["Reconcile summary and resolve remaining blockers before signature"]
```

The business workflow above is implemented by the three skills and application controls below. Home records processing progress throughout the automated stages. Temporary provider failures use bounded retries; validation permits one correction within the same three-call limit. An unavailable deal summary leaves a valid assessment reviewable, with counsel able to write the summary. Missing material sources require a recorded disposition and follow-up owner.

## 3. Skill architecture and model use

The workflow calls three reusable skills in order. Each has a defined input, output and responsibility. The pipeline handles failures and retries.

The implementation lives in `backend/app/skills/`. Each skill has a named folder with `SKILL.md` (YAML name/description and Markdown instructions), plus a Python module with typed inputs/outputs and a callable entry point independent of the UI and run database. The assessment and summary modules load their model instructions from those files; document intelligence runs deterministic parsers and OCR. Supporting components remain ordinary functions.

```mermaid
flowchart LR
    inputs["Matter JSON or uploaded files"] --> extract["1. Document intelligence: Word XML and Docling/OCR"]
    extract --> evidence["Actual amendments and located evidence"]
    policy["Standard MSA and playbook"] --> retrieval["Reference links, definition dependencies and optional local BGE ranking"]
    evidence --> retrieval
    retrieval --> assess["2. Matter assessment: structured findings and selected source IDs"]
    assess --> validate["Python attaches exact text and checks coverage, policy conditions and roles"]
    validate --> route["Python derives the matter next step"]
    route --> summary["3. Deal summary: cited 3–5 sentence draft"]
    summary --> counsel["Human review, overrides and sign-off"]
    counsel -->|"Changed decisions"| updated["Recalculate position; mark saved summary for reconciliation"]
    assess -.-> client["Shared OpenAI Responses client"]
    summary -.-> client
    client -.-> models["Configured assessment and summary models"]
```

Solid arrows show the workflow order. Dotted arrows show the two skills using the same model connection; responses return to the calling skill. Extraction, retrieval and application controls run locally. If incorporated PDF terms exceed the assessment budget, a supporting model call checks them in sections before the matter assessment. The [code map](../code-map.md) shows the runtime components and storage.

### Skill contracts and boundaries

| Skill | Receives | Produces | Responsibility / boundary |
|---|---|---|---|
| Document intelligence | Deal facts, tracker, cover note, other context and referenced DOCX/PDF/image files | Original/proposed clause versions, revision spans and metadata, extracted evidence with source IDs/locators/versions, tracker discrepancies and extraction gaps | Extract and organise evidence. Input loading and individual document extraction can run independently. No judgement that a change is legally acceptable; no silent omission of an unreadable source. |
| Matter assessment | Actual amendments, prepared evidence, baseline MSA and playbook | Per-amendment change explanation, policy classification, conditions and their factual basis, recommendation, rationale, counter-language, proposed escalation roles, supporting citations, dependencies and unresolved findings | Reason across the whole matter: defined-term effects, prior-concession applicability, conflicting terms and purported approvals. Cannot grant sign-off, complete user review or execute external actions. Use one request when it fits the input budget; otherwise keep related amendments together in checked batches. |
| Deal summary | Validated assessments, code-calculated next step, outstanding actions and current user decisions | Cited 3–5 sentence AI draft for the account executive | Show the read-only draft after Recommendations. Counsel can edit a prefilled copy. |

### Application controls and failure behaviour

| Application responsibility | Behaviour |
|---|---|
| Orchestration | Wait for all expected input-processing outcomes before assessment; retain missing/unreadable evidence in the manifest. Bound retries and show interrupted or failed runs. |
| Validation | Check structure, actual-amendment coverage, evidence references/excerpts and explicit policy conditions. Invalid assessment batches and summaries can receive one correction within the shared call limit; invalid attachment-section findings stop the review. Unresolved failures remain visible. |
| Decision aggregation | Calculate the final next step and outstanding roles from validated assessments and current human decisions under the playbook. Model recommendations do not override these controls. |
| Review and escalation | Record actual passage views, document openings and clause confirmations against versions; enforce completion before submission. Freeze submitted terms and invalidate affected review/sign-off state after changes. |
| Review outputs | Preserve user edits and flag stale summaries for reconciliation. |
| Traceability | Persist original AI proposals, overrides, source versions, model settings, processing outcomes and user actions by run. |

### Model connection and task settings

Verity uses the direct OpenAI Responses API. The large model is `gpt-6.2-sol` and the small model is `gpt-6.1-terra`, both with medium reasoning. Each task has its own prompt and output validation. See the [README](../../README.md) for setup.
| Task | Implementation / selected configuration | When it runs |
|---|---|---|
| Revision extraction and document evidence | Python and Docling/OCR; no generative model API | Once per input version; reuse unchanged extracted evidence. |
| Contractual assessment | Large model with local token estimates | Run after evidence assembly and when substantive inputs or policy change. |
| Deal summary | Small model with a shorter output limit | Run after assessment; refresh when requested. Changed decisions mark the saved summary for reconciliation. |
| Exact checks and workflow controls | Python; no model API | During validation, overrides, review completion, escalation. |
| Separate source-support check | Configured assessment model in the separate evaluation runner | Check saved explanations against their declared sources; does not change counsel decisions or establish independent legal accuracy. |

Select model settings in configuration. Processing history records the model used for each response.

### Model selection and efficiency

Reuse extracted evidence, embeddings and saved assessments. Allow up to three calls per model task. A failed assessment batch or deal summary can use one of those calls to correct its output with validation feedback. An invalid attachment section stops the review. Back off on temporary failures and respect provider retry times. Track calls, tokens and latency.

Assessment requests keep related clauses together within one configured input budget. Requests run in sequence without a local per-minute limiter. Checked batches carry over on retry when the review inputs and model are unchanged. Overload retries wait 10 and 30 seconds when the provider gives no timing. Verity attaches exact markup citations. G4 acceptance requires three cited checks for merchant group, agreement validity and concession scope.

Confirm structured-output support, quota and provider data terms during setup. Evaluate contract findings and citation quality against source material.


## 4. What happens and how

| Stage | What it does | How it works |
|---|---|---|
| Start review | Establish the exact inputs used by the run. | A repository adapter populates the input sections. Store their values and source content versions against a run ID so later changes do not alter the record of an earlier review. |
| Process in background | Let the user leave the page and return to progress or results. | The API queues a run; a Python worker records stages and outcomes in SQLite. Home polls for status. Interrupted runs are identified and can be retried. |
| Capture Word amendments | Preserve what was inserted and deleted. | Read revision XML, reconstruct original/proposed clauses and retain revision IDs, authors, dates and clause locations. Detect unsupported revision structures. Keep the original DOCX unchanged. |
| Extract attachments | Make supporting evidence available for assessment and inspection. | Docling extracts PDF text blocks and tables, using OCR for scans and images. Keep the original page or image reference on each passage. |
| Reconcile | Identify amendments omitted or misrepresented in the tracker. | Compare actual DOCX changes with structured redlines by clause and wording. Include actual changes in the assessment; use supplied structured redlines where there is no markup. |
| Retrieve evidence | Give the model relevant, traceable context for each amendment. | Match playbook positions by clause, schedule, definition or named topic and follow related clauses and policy references. Always include general rules and the approval matrix. Keep the full playbook for incorporated terms or unmapped amendments. When local BGE weights are installed, rank optional passages by cosine similarity and retain neighbouring PDF blocks on the same page. Otherwise use reference links and document context. Keep short and incorporated documents whole. SQLite caches vectors by passage content. |
| Assess amendments | Explain effects and propose the contractual position. | Count the full prompt and keep linked clauses together. When a required full-PDF review makes a linked group too large, check the PDF in sections first and use the cited findings in the matter assessment. Respect provider retry timing when a temporary failure occurs. |
| Validate | Identify incomplete or unsupported output. | Resolve short evidence IDs and selected policy rules to exact source passages. Check amendment coverage, policy routing and numerical conditions. When the matter is batched, recheck combined findings for conflicts before making the review available. |
| Consolidate | Produce a consistent matter position. | Aggregate clause actions using playbook rules and identify all required escalation roles. Generate the 3–5 sentence AI deal summary from validated findings, with selected source references stored per sentence. |
| User review | Verify evidence and decide the position. | Show material issues first while retaining routine changes and explicit clause confirmation. Citation clicks open source passages and record evidence views; overrides require reasons and preserve the AI proposal. |
| Review decision | Link each clause to its confirmation, decision and any approvers. | Show the next step derived from the clause decisions, its reason and any counsel changes. Clause overrides take a recommendation and a comment. Preserve the original AI assessment and keep Sales follow-up with its cited finding. |
| Save review | Save the next step and accepted summary after a short confirmation. | If escalating, send to the applicable sign-off roles and freeze the submitted terms, any saved clause comments and evidence for the reviewer. |
| Escalate | Obtain decisions on terms beyond the user's counsel authority. | Show the assigned roles, exact terms, reason and citations. Reviewers can inspect sources at their discretion and approve or decline frozen terms with a mandatory comment. Historical returned decisions remain readable; a new decline puts the matter back in progress for negotiation. All named roles must accept before counsel can record a signature, with ordinary review blockers still enforced. Prevent self-approval and hard-line waivers. |
| Update the review | Keep outputs aligned with human decisions. | Recompute the position after overrides and escalation outcomes. Changed terms invalidate affected review/sign-off state. Keep user edits and mark the summary for review. |
| Record history | Explain what happened during the run. | Persist user actions (views, confirmations, overrides, submissions and decisions) and automated events (extraction, model/version, validation, retries, duration and cost where available), linked by run ID. Show a readable timeline; do not store private model reasoning. |

Escalation reviewers see the submitted clauses as links to their assessments, with sign-off status and decision controls below. Superseded submissions remain labelled and do not link to a newer assessment. Submitted wording and counsel comments remain saved in the escalation record.

The escalation matrix and clause-specific routes are in the [playbook](../../playbook.md#approval-matrix). They define who can decide each contract exception. Demo identities simulate those roles; production authentication and access control are outside the initial build.

## 5. Final outputs

| Output | Contents / interaction |
|---|---|
| Matter overview | Run title, merchant, deal details, processing/review status, key risks, evidence gaps, recommended next step and outstanding escalations. |
| Cover note | Show merchant counsel’s original note with its source reference as context for the amendment review. |
| Clause assessments | Original/proposed wording and revision view; actual effect, playbook classification, recommendation, conditions, rationale, counter-language and escalation roles. |
| Cross-document findings | Relevant concessions, definition dependencies, conflicting terms, tracker discrepancies and Sales commitments, linked to affected assessments. |
| Evidence viewer | Word citations download the original DOCX. The clause comparison stays in the review. PDFs open at the cited page, and images show the original. Policy and deal registry citations open the relevant section or field. |
| Deal summary | Preserve the AI draft with a separate Sources section beneath its text, using the shared document and location labels. Store each sentence's supporting references for checks. Counsel can edit a copy that reflects reviewed decisions, blockers, pending sign-offs and next actions; its text does not inherit the AI draft's citations. |
| Matter next step | `ready_to_sign`, `negotiate` or `escalate`, with justification and required roles, derived under the playbook. |
| Escalation packet | Exact proposed terms, counsel’s reason, named roles, citations and submitted version. Pending and recorded decisions remain visible. |
| Run history | User and automated events with actor, action, timestamp, reason where relevant and affected version. |

Each cross-document finding carries its own citations, displayed beside the finding with the document name and page or section. Uncertainty identifies the missing information and cites available context where possible. Related-clause links resolve against the extracted agreement, including whole sections and schedules; missing sources remain explicit.
Reasoning has its own source references. The full clause evidence list combines those with finding, condition, amendment and policy sources for review controls and the Evidence section.

Material discrepancies between merchant counsel’s explanation and the documents appear under the affected amendment, with supporting citations.

Original sources remain accessible before review completion. The completion gate protects Save review and escalation submission. Approval resolves the submitted exception. Counsel must resolve any remaining blockers before signing. External communication remains a user action.

## 6. Technical stack

| Component | Technology | Responsibility |
|---|---|---|
| Browser interface | React + TypeScript | New run, organised inputs, Home/progress, clause comparison, evidence viewer and review tracker. |
| API and workflow | Python + FastAPI | Coordinate skills, serve evidence, enforce review gates and expose outputs. |
| Background processing | In-process Python worker thread; run state in SQLite | Process runs while the user navigates elsewhere; persist progress and failures. Interrupted work requires an explicit retry after restart. |
| Word revisions | ZIP/XML parser | Preserve revisions and reconstruct clause versions without PDF conversion. |
| PDF/image extraction | Docling + OCR | Process text PDFs, scanned PDFs and screenshots with source locations. |
| Model connection | Shared Python client | Assessment and summary use configured models and separate prompts. |
| Structured AI output | Pydantic + shared model connection | Define skill contracts and validate assessments and summaries from the configured provider. |
| Persistence | SQLite + local source/evidence files | Store run inputs, versions, results, review progress, escalation decisions and history. |

## 7. Pain points addressed

| Pain point | Risk | Time burden | How the future state addresses it |
|---|---|---|---|
| Hidden material changes | High | High | Extract actual Word revisions, check definition dependencies and highlight material effects with cited evidence. |
| Repeated playbook checks | High | High | Present applicable policy, fallback conditions and eligibility checks beside each amendment. |
| Locating previous concessions | High | High | Extract supporting agreements, identify relevant concessions and check group, validity and scope, with pinpoint citations. |
| Reconciling conflicting information | High | Medium | Compare authoritative markup, tracker, cover note and supporting evidence; flag discrepancies explicitly. |
| Volume of routine redlines | Low | High | Prioritise material issues and keep routine changes available for explicit user review. |
| Identifying required approvals | Medium | Medium | Identify named escalation roles from the playbook and prepare exact terms, rationale and evidence for sign-off. |
| Preparing Sales updates | Low | Low | Draft an editable 3–5 sentence summary reflecting reviewed decisions, blockers and next steps. |

Risk and time ratings are carried from the [as-is assessment](as-is-process.md#4-pain-point-assessment). The ratings are qualitative.

### Document-opening tracker

Count each unchanged source document once per person within a run. The header counts all listed documents. Each clause counts its required documents for completion, and counsel confirms the assessment separately. History records which citation each person opened. The count resets when a source changes.

### Inconclusive assessment

Keep the extracted evidence and any previous AI draft available. Commercial Counsel can record Counter, Escalate or Reject with a mandatory comment after opening the required documents. Recording the decision confirms that clause review. Accept is unavailable; non-negotiable terms cannot be waived and escalation requires an identified playbook route. A review that stops after extraction can open this same flow. Deal facts remain supplied by the selected registry record. The normal deal-summary and save-review controls still apply.
