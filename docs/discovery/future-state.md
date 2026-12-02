# Discovery | Future-state Commercial Legal redline review

Verity prepares a cited review of a merchant's proposed amendments. Commercial Counsel checks the sources, decides the clause positions and accepts the update for Sales. Any exception goes to the roles named in the playbook. The goal is to spend less time assembling evidence while keeping each material decision traceable.

[As-is process](as-is-process.md) · [Dataset conventions](../dataset.md) · [Negotiation playbook](../../playbook.md) · [Design decisions](../decisions.md)

## 1. From intake to decision

```mermaid
flowchart TD
    saved["Open a saved example"] --> review
    start["Select a deal and upload tracked Word markup"] --> prepare["Extract and reconcile amendments, then find related evidence"]
    prepare --> assess["Assess the clauses and validate the draft"]
    assess -->|"Valid"| draft["Derive the next step and draft the Sales summary"]
    assess -->|"Unresolved"| manual["Keep the evidence available for retry or manual review"]
    manual --> review
    draft --> review["Counsel opens sources and confirms or overrides each clause"]
    review --> summary["Counsel accepts or edits the current Sales summary"]
    summary --> complete{"Can counsel complete the review?"}
    complete -->|"Resolve outstanding checks"| review
    complete -->|"Yes"| save["Save the position and accepted summary"]
    save -->|"Ready to sign or Negotiate"| handoff["Counsel communicates the position"]
    save -->|"Escalate"| submit["Send the frozen terms to the required internal reviewers"]
    submit -->|"Any reviewer declines"| progress["In progress: counsel revises the terms"]
    progress --> review
    submit -->|"All required reviewers approve"| finish["Counsel reconciles the summary and resolves any remaining blockers"]
```

### Inputs and evidence

**New run** starts with the mock deal registry. Selecting a merchant supplies the deal facts, cover note and redline tracker, and the title defaults to the merchant's name. An uploaded tracked-changes Word file supplies the amendments if one is selected. Otherwise the review uses the tracker. Supporting PDFs, Word files and images are optional. A new local database opens with eight saved reviews that can be explored without a model key.

Word revision XML establishes the actual amendments and the before-and-after wording. When the input manifest references both Word markup and a tracker, Verity compares them and flags discrepancies. Brightwater uses its tracker in both fresh and saved reviews. The original cover note stays visible. Material discrepancies between the note and the documents appear beside the affected clause.

Docling extracts text from PDFs and images and uses OCR for scans. Source links take counsel to the original Word file, the cited PDF page, the image, or the relevant registry or policy passage. Missing or partial evidence stays visible. A prior concession needs evidence of merchant group, whether the agreement is still in force and whether the proposed scope is the same or narrower.

## 2. What each role gets

| Role | What they see and do |
|---|---|
| Commercial Counsel | The work queue, the merchant's original note and each proposed clause with its before-and-after wording, playbook position, evidence and recommended action. Fresh AI assessments show a short cited reason next to the action and fuller reasoning below. Non-negotiable changes appear first, followed by inconclusive clauses and recommendations to counter, escalate or reject. |
| Internal sign-off reviewer | A worklist grouped by submission. Each affected clause retains its own decision and shows the exact submitted terms, counsel's comment and cited evidence. General Counsel works from **Needs review**, **Accepted** and **Declined**. Historical **Returned** records remain readable. |
| Account Executive | A counsel-approved update covering the current position, material blockers, outstanding approvals and next actions. The AI draft is three to five sentences with sources below it. Counsel can accept it or edit a copy and sends the update themselves. |
| General Counsel in Overview | Current workload, completed reviews, waiting decisions, escalated matters and average turnaround, with weekly activity and clause classifications. The personal worklist counts submissions. Portfolio decision counts are per submitted clause and required role. |

Average turnaround is elapsed time from creation to the first completed counsel review. The period filter applies to historical activity and turnaround. Archived matters leave current workload counts. Active review time and time saved would need measurement in a counsel-led pilot. [Overview calculations](../../backend/app/overview.py)

## 3. Review and sign-off rules

- **Evidence and confirmation.** Opening an unchanged source counts once per person within the run. Each clause still needs confirmation. A changed source resets its opening record. The short reason, fuller reasoning and supporting findings carry their own citations. Together with amendment and condition sources, these determine the required evidence for the clause.
- **Counsel owns the position.** An override requires a reason and preserves the AI assessment. Python derives **Ready to sign**, **Negotiate** or **Escalate** from the current clause decisions. An outstanding escalation takes priority and other blockers stay visible. A change to decisions or sign-off can require counsel to reconcile the summary.
- **Save requires a complete review.** Counsel opens the required documents, confirms each clause and accepts a current summary. An unavailable material source needs a recorded disposition and owner. The AI draft keeps its citations. Edits by counsel are stored separately.
- **Sign-off is for the submitted terms.** Reviewers approve or decline with a comment. The backend checks authority and prevents self-approval or a waiver of a hard line. A decline returns the matter to **In progress**. Changes that affect the submitted terms invalidate the affected sign-off. Before recording signature, counsel resolves outstanding blockers and obtains every required approval. Signed reviews are read-only.
- **A failed draft has a manual route.** The assessment requires one answer for each detected amendment. If the draft fails validation, counsel can use the saved evidence to record **Counter**, **Escalate** or **Reject** with a comment. Recording the decision confirms the clause. Escalation requires an identified playbook route, and the usual summary and save checks apply.

**History** records evidence openings, confirmations, overrides and decisions against the relevant version. **Processing** records extraction, model calls, validation and retries. Archiving preserves the review history. The prototype uses simulated identities for Commercial Counsel and General Counsel.

## 4. What runs behind the review

The Python pipeline calls three skills in order. Each has a defined input and output and can be called independently of the browser.

| Skill | Responsibility |
|---|---|
| Document intelligence | Reconstruct Word changes, recover evidence with source locations and record extraction gaps. |
| Matter assessment | Compare the amendments with the standard MSA, playbook and retrieved evidence. Return proposed decisions, conditions, risks, counter-language and source IDs. Python attaches exact source text and checks coverage, policy conditions and routes. |
| Deal summary | Use the validated positions and decisions to draft the Account Executive update, with sources stored for each sentence. |

Evidence selection follows clause references and defined terms, with optional local BGE ranking for supporting passages. If a required PDF cannot fit alongside linked clauses, the pipeline checks it in sections and carries the cited findings into assessment. Provider retries are bounded. Assessment and summary tasks can receive one correction with feedback within their call limit. If the summary fails, counsel can write one from the valid assessment.

React presents the workspace. FastAPI connects it to the Python pipeline and review controls. SQLite stores review versions, source references and decisions. The standalone evaluation runs against saved AI outputs and checks both the integrity of stored references and whether the cited sources support each explanation. [Runtime code map](../code-map.md) · [Evaluation guide](../../evaluation/README.md)

A later integration could replace the mock registry and manual uploads with deal and document systems. The prototype demonstrates the review and sign-off workflow on the supplied matters. A pilot would measure missed material issues, the usefulness of the evidence and time spent by counsel.
