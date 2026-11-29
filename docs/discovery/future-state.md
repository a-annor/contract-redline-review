# Discovery | Future-state Commercial Legal redline review

The tool prepares a cited assessment of the merchant's actual amendments. The user verifies evidence, confirms or overrides recommendations, and escalates exceptions to the roles required by the playbook.

The local prototype implements this direction as a controlled workflow with three skills, not an autonomous agent. The [decision log](../decisions.md) distinguishes accepted design choices from proposals. Live model testing is currently paused: the selected OpenRouter endpoint was unavailable, so end-to-end model quality has not been established. The [as-is process](as-is-process.md) provides the business baseline; the [dataset conventions](../dataset.md), [standard MSA](../../msa_standard.md) and [playbook](../../playbook.md) remain the sources for dataset conventions, contract wording and negotiation rules.

## 1. New run and inputs

Login offers Jane Doe (Commercial Counsel) or Alex Morgan (General Counsel) using a centred, underlined profile switch below Sign in. The app header shows the selected person and Sign out. Commercial Counsel’s matter filter is ordered Ready for review, In progress, Escalated, Returned, Escalation completed, Negotiated, Signed and Failed. Its three queue counts are Ready for review, In progress and In escalation review. Returned requires amendment and renewed review; Escalation completed means the current named-role decisions are recorded, rather than that the proposed terms are cleared. Detailed processing stages appear in Processing. Archived runs have their own reversible visibility view; archiving preserves terms, status and audit history. Negotiated and Signed require explicit user confirmation after completed review and sign-offs; Signed reviews are read-only. The Review tab ends with the editable Sales update after clause findings and escalations.

**New run is a dedicated page** (`#new`). Search by merchant or deal reference and select a supplied deal. The prototype uses `matters.json` as a mock deal registry, then displays its read-only deal details and organised document inputs. A small clickable **From deal registry** note in the review opens the source record; the underlying evidence remains available to the engine. Typing a different search clears the old selection before another review can start. Cover note and tracker entries reference the selected record; attachments keep their original filenames. Explicit demo bucket labels live in `data/input-buckets.json`, separate from file format and review decisions.

Commercial Counsel Home provides **New run** and existing merchant runs, including an **Escalated** filter for current submitted terms awaiting decisions. New run is absent from the detailed matter view. General Counsel Home provides **Needs review, Accepted, Declined and Returned** counts and matching filters, plus an **Overview** button. Rows group that person’s clause decisions by escalation submission. A request can contain several clauses; opening it goes to the exact submitted terms. Personal counts and filters count requests, while each clause retains its own decision. Pending decisions keep a request in Needs review; completed requests show returned or declined outcomes before acceptance. Previous terms remain identified. Escalations live within their matter rather than a separate navigation area. Deal details from the supplied matter remain visible above the clause review; missing optional metadata is omitted. Document references are grouped into **Uploaded documents** and **Standard documents**, with Deal registry, Negotiation playbook and Standard MSA in the latter. Document extraction results use Completed or Failed; missing and partial evidence remains visible. Internal version identifiers remain in the API and exported audit record rather than human-facing labels. **History** records user actions, while **Processing** records extraction, model calls, validation, failures and retries. Processing status is separate from the contractual next step: a completed AI run means **ready for user review**, not ready to sign.

| Field / section | Initial build | Later integration |
|---|---|---|
| Run title | User enters a title. | Same. |
| Merchant | Search the mock deal registry and select a deal to populate the sections below. | Connect the same selection flow to a deal database. |
| Deal details | Load the selected matter's structured metadata. | Populate from the connected deal record. |
| Redlines | Load tracker entries and the authoritative DOCX markup where supplied. | Upload markup and an optional tracker. |
| Cover note | Load merchant counsel's note. | Paste text or upload a document. |
| Supporting documents | Load the matter's referenced files. | Upload and categorise attachments. |
| Other | Additional files from the selected pack, if any; a document bucket, not a context text box. | Upload other documents. |

Demo data uses the same extraction and assessment pipeline as external manifests; model unavailability is reported instead of replaced with demo findings. Upload integration is deferred. Input categories organise evidence; they do not establish its authority or override the playbook.

### Leadership overview

General Counsel opens **Overview** where Commercial Counsel sees **New run**. The personal worklist contains assigned current requests and that person’s recorded decisions; the Overview provides a read-only portfolio view. Four overall KPIs lead the dashboard: Total matters, Waiting decisions, Failed reviews and Average turnaround. Weekly workload and amendment-classification lines follow; there is no separate Workload heading or Turnaround section.

| Section | Information and calculation |
|---|---|
| Workload | Four overall KPIs, a vertical status-count chart ordered Ready for review, In progress, Escalated, Returned, Escalation completed, Negotiated, Signed, then Failed, and weekly workload lines. Each matter counts once per week for each activity: creation, completed user review and signature. |
| Escalation decisions | A bar chart shows Needs review, Accepted, Declined and Returned for current submitted terms, once per clause and required role. The Waiting decisions KPI uses the same Needs review count. Exclude stale packets and archived matters; filter by the exact owner role. Like current matter status, these counts remain visible regardless of the selected historical period. Personal decision lists remain on Home. |
| Amendment classifications | Weekly lines for the playbook’s four classifications: Within standard, Within fallback, Outside playbook and Non-negotiable. Count each matter/clause once under its initial classification at its first dated prepared review. Later overrides do not rewrite history. Missing or conflicting classification snapshots are omitted and reported in the API. |
| Turnaround | One **Average turnaround** KPI: arithmetic mean of run creation to first completed user review. Show the elapsed time, or `-` when no completed sample exists. The API retains sample counts and excludes invalid timestamps. |

Area options match the playbook’s escalation roles: Head of Commercial Legal, General Counsel, Credit Risk, Finance (Pricing), Head of Privacy and Head of Information Security, plus All areas. Role filters apply to source-linked clause routes; decision counts include only the selected owner. Routine matters without an escalation route remain in All areas. Period controls recorded trends and turnaround; it does not hide older decisions still waiting. Archived work remains in historical activity but leaves the current workload. Trend charts use UTC Monday-to-Sunday weeks and expose exact values through pointer or keyboard selection. Period boundaries may contain partial weeks; only events inside the selected period count. There are no expandable count tables. No time savings, financial exposure or staffing capacity is inferred from these records.

## 2. Future-state workflow

```mermaid
flowchart TD
    newRun["User creates run: title and merchant"]
    newRun --> demo["Search mock deal registry: select deal and populate details and inputs"]
    demo --> start["Start review"]

    start --> inputs["Read deal facts, tracker, cover note, playbook and standard MSA"]
    start --> word["Document intelligence: extract DOCX revisions and reconstruct original/proposed clauses"]
    start --> docling["Document intelligence: Docling extracts PDFs and OCR scans/screenshots"]

    word --> reconcile["Reconcile actual markup against tracker; flag discrepancies"]
    inputs --> evidence["Assemble evidence with source IDs, categories and locations"]
    reconcile --> evidence
    docling --> evidence

    evidence --> assess["Matter assessment skill: explain changes, apply policy and check cross-document effects"]
    assess --> validate["Validate amendment coverage, output structure, citations and explicit policy conditions"]
    validate --> valid{"Usable assessment?"}
    valid -->|No| retry{"Correction attempts remaining?"}
    retry -->|Yes| correction["Correct output using validation findings"]
    correction --> validate
    retry -->|No| blocked["Show unresolved processing issues; offer retry"]
    valid -->|Yes| routing["Calculate next step and named escalation roles"]
    routing --> summary["Sales summary skill: draft from validated findings"]
    summary --> available["Home: ready for user review"]

    available --> userReview["User opens cited source documents, checks assessments and confirms or overrides"]
    userReview --> updated["Revalidate decisions; update next step, escalation roles and summary"]
    updated --> gate{"Required source documents opened and clauses confirmed?"}
    gate -->|No| userReview
    gate -->|Yes| complete["Review complete: Excel download enabled"]

    complete --> next{"Recommended next step"}
    next -->|ready_to_sign| sign["User communicates readiness and Sales summary"]
    next -->|negotiate| negotiate["User prepares counter-positions and Sales update"]
    next -->|escalate| escalation["Show who, exact terms, reason and cited evidence"]
    escalation --> submit["User submits frozen escalation version"]
    submit --> decision["Named roles record Accept, Decline or Return"]
    decision --> actions["Update outstanding actions and contractual position"]
    actions --> changed{"Terms or assessments changed?"}
    changed -->|Yes| userReview
    changed -->|No| communicate["User finalises Sales update with current decision status"]
```

The business workflow above is implemented by the three skills and application controls below. Home records processing progress throughout the automated stages.

## 3. Skill architecture and model use

Use one controlled workflow with three reusable skills. A skill is a module with a defined input, output and responsibility; it is not a separate autonomous agent or necessarily a single model call. Code controls the execution order, failures and retries.

The implementation lives in `backend/app/skills/`. Each skill has a named folder with `SKILL.md` (YAML name/description and Markdown instructions), plus a Python module with typed inputs/outputs and a callable entry point independent of the UI and run database. The assessment and summary modules load their model instructions from those files; document intelligence runs deterministic parsers and OCR. Supporting components remain ordinary functions.

```mermaid
flowchart LR
    source["Matter inputs and source files"] --> intelligence["Skill 1: document intelligence - parsing and Docling/OCR"]
    intelligence --> evidence["Evidence records and actual amendments"]
    evidence --> assessment["Skill 2: matter assessment"]
    policy["Playbook and standard MSA"] --> assessment
    assessment --> validation["Application code: validate findings and calculate next step"]
    validation --> summary["Skill 3: Sales summary"]
    summary --> review["Application code: user review, escalation, history and export"]
    review -->|"Changed decisions"| validation
    assessment -.->|"Assessment prompt"| connection["Shared Python model connection"]
    summary -.->|"Summary prompt"| connection
    config["Configured model name"] -.-> connection
    connection -.-> model["Configured model API"]
```

Solid arrows show the workflow order. Dotted arrows show the two skills using the same model connection; responses return to the calling skill. Extraction and application controls do not call the generative model.

### Skill contracts and boundaries

| Skill | Receives | Produces | Responsibility / boundary |
|---|---|---|---|
| Document intelligence | Deal facts, tracker, cover note, other context and referenced DOCX/PDF/image files | Original/proposed clause versions, revision spans and metadata, extracted evidence with source IDs/locators/versions, tracker discrepancies and extraction gaps | Extract and organise evidence. Input loading and individual document extraction can run independently. No judgement that a change is legally acceptable; no silent omission of an unreadable source. |
| Matter assessment | Actual amendments, prepared evidence, baseline MSA and playbook | Per-amendment change explanation, policy classification, conditions and their factual basis, recommendation, rationale, counter-language, proposed escalation roles, supporting citations, dependencies and unresolved findings | Reason across the whole matter: defined-term effects, prior-concession applicability, conflicting terms and purported approvals. Cannot grant sign-off, complete user review or execute external actions. Start with one matter-level call; add targeted calls only if evaluation identifies a need. |
| Sales summary | Validated assessments, code-calculated next step, outstanding actions and current user decisions | Editable 3–5 sentence Sales update with references to supporting findings | Communicate the current position. Introduce no new contractual findings and do not imply pending sign-off has been granted. A summary can be refreshed without rerunning contractual assessment. |

### Application controls and failure behaviour

| Application responsibility | Behaviour |
|---|---|
| Orchestration | Wait for all expected input-processing outcomes before assessment; retain missing/unreadable evidence in the manifest. Bound retries and show interrupted or failed runs. |
| Validation | Check structure, actual-amendment coverage, evidence references/excerpts and explicit policy conditions. Invalid outputs receive bounded correction; unresolved failures are visible and cannot become a completed assessment. |
| Decision aggregation | Calculate the final next step and outstanding roles from validated assessments and current human decisions under the playbook. Model recommendations do not override these controls. |
| Review and escalation | Record actual passage views, document openings and clause confirmations against versions; enforce completion in export/submission functions. Freeze submitted terms and invalidate affected review/sign-off state after changes. |
| Communication and export | Preserve user edits, flag stale summaries for reconciliation and export current reviewed decisions with pending escalations labelled. |
| Traceability | Persist original AI proposals, overrides, source versions, model settings, processing outcomes and user actions by run. |

### Model connection and task settings

The accepted starting provider is OpenRouter free inference through one shared Python module. The configured endpoint is `openai/gpt-oss-120b:free`; it returned HTTP 404 during the synthetic-data availability check. Live evaluation is paused after the availability check. No replacement endpoint has been selected, and assessment quality remains unverified.

| Task | Implementation / selected configuration | When it runs |
|---|---|---|
| Revision extraction and document evidence | Python and Docling/OCR; no generative model API | Once per input version; reuse unchanged extracted evidence. |
| Contractual assessment | Configured OpenRouter free endpoint; request higher reasoning effort where supported | After evidence assembly; rerun when substantive inputs or policy change, not merely on page refresh. |
| Sales summary | The same configured endpoint; request lower supported reasoning effort and a concise output contract | After validation/routing and when reviewed decisions change. This is a lighter configuration, not a claim that a separate cheaper model has been selected. |
| Exact checks and workflow controls | Python; no model API | During validation, overrides, review completion, escalation and export. |
| Optional semantic checker | Explore local Kev on narrowly scoped claim/passage support questions | Evaluation experiment only. Not required in the initial workflow and cannot skip amendments, grant clearance or replace the full assessment. |

**Simple model configuration:** keep one model name in configuration and API calls in one shared Python module. Assessment and summary use their own prompts and appropriate supported reasoning settings. Changing provider may require updating that module, rather than changing the evidence or review workflow. Record the model/settings used and rerun evaluation when switching. No adapter framework is needed.

Google remains a manually configured alternative, not an automatic fallback. Changing provider or endpoint requires explicit selection and renewed evaluation; it does not establish equivalent output quality or supported settings.

### Model selection and efficiency

Reuse extracted evidence and saved assessments when inputs are unchanged. Refresh the summary independently after user decisions change, use supported task-appropriate reasoning settings and bound correction attempts. Track calls, tokens, latency and reported cost per run to compare quality and efficiency. Handle rate limits and unavailable endpoints with a visible status and retry action; do not fabricate a review or silently select another model.

Resume live evaluation only after selecting and verifying an available endpoint. Confirm structured-output support, quota and provider data terms during setup. A successful connection alone does not validate contractual assessment or citation quality.

[Kev](https://github.com/jaredpalmer/kev) remains an optional local experiment for narrow citation-support checks, not a selected dependency or replacement for the generative model.

## 4. What happens and how

| Stage | What it does | How it works |
|---|---|---|
| Start review | Establish the exact inputs used by the run. | A repository adapter populates the input sections. Store their values and source content versions against a run ID so later changes do not alter the record of an earlier review. |
| Process in background | Let the user leave the page and return to progress or results. | The API queues a run; a Python worker records stages and outcomes in SQLite. Home polls for status. Interrupted runs are identified and can be retried. |
| Capture Word amendments | Preserve what was inserted and deleted. | Read revision XML, reconstruct original/proposed clauses and retain revision IDs, authors, dates and clause locations. Detect unsupported revision structures. Keep the original DOCX unchanged. |
| Extract attachments | Make supporting evidence available for assessment and inspection. | Docling extracts text PDFs and performs OCR on scanned PDFs and images. Retain page/image references and extraction status alongside original files. |
| Reconcile | Identify amendments omitted or misrepresented in the tracker. | Compare actual DOCX changes with structured redlines by clause and wording. Include actual changes in the assessment; use supplied structured redlines where there is no markup. |
| Assemble evidence | Give the model organised, traceable context. | Assign stable evidence IDs to passages and matter fields, with source, category, locator and version. Include baseline wording, policy and referenced documents. No vector database is initially needed for this dataset. |
| Assess amendments | Explain effects and propose the contractual position. | The LLM returns structured clause assessments: actual change, classification, conditions, recommendation, rationale, counter-language, escalation roles and citations. It checks definition dependencies, prior concessions, conflicting documents and Sales commitments. |
| Validate | Identify incomplete or unsupported output. | Code checks actual-amendment coverage, schema/enums, citation IDs/locators and matching excerpts. Explicit numerical conditions and encoded policy constraints receive deterministic checks. Semantic correctness is assessed through evaluation and user review. Correction attempts are bounded; unresolved failures remain visible. |
| Consolidate | Produce a consistent matter position. | Aggregate clause actions using playbook rules and identify all required escalation roles. Generate the 3–5 sentence Sales summary from validated findings, with links to supporting assessments. |
| User review | Verify evidence and decide the position. | Show material issues first and group routine edits while retaining explicit clause confirmation. Citation clicks open source passages and record evidence views; overrides require reasons and preserve the AI proposal. |
| Complete review | Enforce the review tracker. | Backend submission and export functions check required source-document openings and clause confirmations against the current version. Each unchanged document counts once per person across sections. Missing material evidence requires an explicit disposition and owner and prevents clearance. |
| Escalate | Obtain decisions on terms beyond the user's counsel authority. | Show who to escalate to, exact terms, reason and policy/evidence citations. Freeze the submitted version; simulated named-role users approve, decline or return it. Support joint sign-offs where required. Prevent self-approval and hard-line waivers. |
| Update and export | Keep outputs aligned with human decisions. | Recompute the position after overrides and escalation outcomes. Changed terms invalidate affected review/sign-off state. Preserve user-edited summary text and flag it for reconciliation rather than silently overwriting it. Excel is available after user review, including pending escalations. |
| Record history | Explain what happened during the run. | Persist user actions (views, confirmations, overrides, submissions and decisions) and automated events (extraction, model/version, validation, retries, duration and cost where available), linked by run ID. Show a readable timeline; do not store private model reasoning. |

The escalation matrix and clause-specific routes are in the [playbook](../../playbook.md#approval-matrix). They define contractual authority, not application access permissions. Demo identities simulate those roles; production authentication and access control are outside the initial build.

## 5. Final outputs

| Output | Contents / interaction |
|---|---|
| Matter overview | Run title, merchant, deal details, processing/review status, key risks, evidence gaps, recommended next step and outstanding escalations. |
| Cover-note assessment | Merchant counsel's original explanation alongside discrepancies found in actual amendments and supporting evidence. |
| Clause assessments | Original/proposed wording and revision view; actual effect, playbook classification, recommendation, conditions, rationale, counter-language and escalation roles. |
| Cross-document findings | Relevant concessions, definition dependencies, conflicting terms, tracker discrepancies and Sales commitments, linked to affected assessments. |
| Evidence viewer | Citation click opens the relevant passage and original source. Word citations show a clause comparison with original DOCX download; PDFs open at the cited page; scans/screenshots show the original beside OCR text. Policy and metadata citations open the relevant section/field. |
| Sales summary | Editable 3–5 sentences reflecting reviewed decisions, blockers, pending sign-offs and next actions, linked to supporting findings. |
| Matter next step | `ready_to_sign`, `negotiate` or `escalate`, with justification and required roles, derived under the playbook. |
| Escalation packet | Exact proposed terms, decision requested, named roles, rationale, citations and submitted version; pending/completed decisions remain visible. |
| Reviewed Excel | Matter summary, clause assessments, cross-document findings, source filenames/locators/excerpts and escalation status. It remains understandable outside the application and labels pending sign-offs. |
| Run history | User and automated events with actor, action, timestamp, reason where relevant and affected version. |

Original sources remain accessible before review completion. The completion gate applies to reviewed Excel export and escalation submission. Approval of one exception does not clear unrelated blockers or imply the entire matter is ready to sign. External communication remains a user action.

## 6. Proposed technical stack

| Component | Technology | Responsibility |
|---|---|---|
| Browser interface | React + TypeScript | New run, organised inputs, Home/progress, clause comparison, evidence viewer and review tracker. |
| API and workflow | Python + FastAPI | Coordinate skills, serve evidence, enforce review gates and expose outputs. |
| Background processing | In-process Python worker thread; run state in SQLite | Process runs while the user navigates elsewhere; persist progress and failures. Interrupted work requires an explicit retry after restart. |
| Word revisions | ZIP/XML parser | Preserve revisions and reconstruct clause versions without PDF conversion. |
| PDF/image extraction | Docling + OCR | Process text PDFs, scanned PDFs and screenshots with source locations. |
| Model connection | One shared Python module + configured model name | Assessment and summary send different prompts through the same connection. Update this module when changing provider; keep the business workflow unchanged. This design and the starting OpenRouter provider are accepted; endpoint availability and assessment quality remain unverified. |
| Structured AI output | Pydantic + shared model connection | Define skill contracts and validate returned assessments. OpenRouter free inference is selected for assessment and summary; the configured endpoint is unavailable and live evaluation is paused. Google is a manual alternative only. |
| Persistence | SQLite + local source/evidence files | Store run inputs, versions, results, review progress, escalation decisions and history. |
| Excel export | openpyxl | Produce the reviewed workbook. |

## 7. Pain points addressed

| Pain point | Risk | Time burden | How the future state addresses it |
|---|---|---|---|
| Hidden material changes | High | High | Extract actual Word revisions, check definition dependencies and highlight material effects with cited evidence. |
| Repeated playbook checks | High | High | Present applicable policy, fallback conditions and eligibility checks beside each amendment. |
| Locating previous concessions | High | High | Extract supporting agreements, identify relevant concessions and check group, validity and scope, with pinpoint citations. |
| Reconciling conflicting information | High | Medium | Compare authoritative markup, tracker, cover note and supporting evidence; flag discrepancies explicitly. |
| Volume of routine redlines | Low | High | Group routine changes and prioritise material issues while retaining explicit user review of every assessment. |
| Identifying required approvals | Medium | Medium | Identify named escalation roles from the playbook and prepare exact terms, rationale and evidence for sign-off. |
| Preparing Sales updates | Low | Low | Draft an editable 3–5 sentence summary reflecting reviewed decisions, blockers and next steps. |

Risk and time ratings are carried from the [as-is assessment](as-is-process.md#4-pain-point-assessment). They are qualitative. These are intended improvements, not measured savings or demonstrated risk reductions.

### Document-opening tracker

Count each unchanged source document once per person within a run, reusing that opening across clauses and sections. The header shows opened documents out of all listed source documents, including while assessment is unavailable. Each clause shows opened documents out of its required sources; the completion controls use those required sources. Opening a document does not confirm its assessments. Citation links still scroll to the selected passage in its extracted context, and original files remain available without mandatory downloads. Passage-view history records only the actual citation clicked; document coverage does not invent passage views. Changing a document invalidates its opening, and one reviewer’s openings do not count for another reviewer.
