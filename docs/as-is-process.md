# Commercial Legal | As-is process

Current-state hypothesis based on the Technical Challenge: Legal, pp. 1–2. Time estimates are deliberately unquantified because the brief provides no activity-level timings.

## Annotated process map

```mermaid
flowchart TD
    A["Sales: enterprise deal approaches signature"] --> B["Merchant counsel: sends marked-up MSA"]
    B --> C["Legal: matter joins review queue"]
    C -.-> C1["WAIT: competing matters and signature pressure"]
    C --> D["Counsel: inspect metadata, cover note and redlines"]
    D -.-> D1["EFFORT: reconcile tracker with actual markup; cover note may understate changes"]
    D --> E["Compare each original and proposed clause"]
    E -.-> E1["EFFORT: routine edits obscure material risks"]
    E --> F["Find playbook position; check tier, volume and entity"]
    F -.-> F1["EFFORT: repeated policy lookup and conditional eligibility checks"]
    F --> G["Inspect definitions, related clauses and supporting files"]
    G -.-> G1["EFFORT: search scattered evidence, read scans, verify precedent scope; hidden dependencies"]
    G --> H{"Clause decision"}
    H --> I["Accept"]
    H --> J["Counter using fallback"]
    H --> K["Reject"]
    H --> L["Identify approval owner"]
    L -.-> L1["WAIT: Risk, Finance or GC sign-off where required"]
    I --> M{"More redlines?"}
    J --> M
    K --> M
    L --> M
    M -- Yes --> E
    M -- No --> N["Consolidate decisions and outstanding approvals"]
    N --> O["Determine next step: sign, negotiate or escalate"]
    O --> P["Draft 3–5 sentence Sales summary"]
    P -.-> P1["EFFORT: synthesise risks, blockers and actions in plain English"]
    P --> Q["Account executive receives update"]
    Q -.-> Q1["IMPACT: delayed visibility may affect deal progress"]
    classDef pain fill:#fff0e0,stroke:#b45309,color:#532900
    class C1,D1,E1,F1,G1,L1,P1,Q1 pain
```

## Activity-level diagnosis

| Step | Manual work | Pain / failure mode | Time driver | Discovery metric |
|---|---|---|---|---|
| Intake and queue | Pick up matter and establish context | Competing negotiations; incomplete or misleading information | Queue waiting and context switching | Queue age; time to first review |
| Reconcile changes | Compare tracker, actual markup and cover note | Transcription discrepancies or changes described as clarificatory | Repeated reading and reconciliation | Minutes per matter; discrepancies found |
| Clause comparison | Read original and proposed wording | Harmless edits dilute attention; material changes missed | Number and complexity of edits | Minutes per redline; material-risk recall |
| Playbook lookup | Find clause position, fallback, conditions and authority | Wrong threshold or policy interpretation | Repetitive lookup per clause | Lookup minutes; decision consistency |
| Cross-document checks | Search prior agreements, DPA, order forms, correspondence and related definitions | Scans difficult to search; historical concession may not apply; hidden downstream impact | Document volume, format and contextual reasoning | Evidence search minutes; missed applicable evidence |
| Decide and route | Accept, counter, reject or identify approval owner | Incorrect concession, fallback wording or approver | Judgement and handoff; approval waiting | Decision minutes; routing accuracy; approval elapsed time |
| Consolidate | Reconcile clause decisions and blockers | Outstanding approvals missed or false readiness | Manual aggregation and rework | Reconciliation minutes; false clearances |
| Update Sales | Draft clear summary and next action | Delayed or inconsistent deal visibility | Manual summarisation | Drafting minutes; summary quality |

## Where to focus discovery

1. **Evidence gathering and clause assessment:** likely the largest controllable active-effort opportunity; validate through timed reviews.
2. **Material-risk detection:** highest consequence if a subtle change is missed, regardless of minutes saved.
3. **Approval waiting:** potentially significant elapsed-time driver, distinct from counsel handling time; validate with approval timestamps.
4. **Routine changes and Sales summaries:** repetitive work that may offer quick capacity gains.

Measure active counsel time separately from elapsed turnaround: queue delay + active review + approval waiting + rework/handoffs. The brief's one-day versus one-week aspiration is stakeholder testimony, not a measured baseline or projected saving.

## Assumptions to validate

- How counsel prioritises the queue and where matter data is stored.
- Frequency of tracker/markup discrepancies, incomplete evidence and historical concessions.
- Typical redline counts, active minutes by activity, approval SLAs and negotiation iterations.
- Whether follow-up and approvals run in parallel or sequentially; the brief does not specify mechanics.
- Who owns the playbook and how updates and past approvals are recorded.
