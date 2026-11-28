# Commercial Legal | Current-state process

## As-is workflow

The process begins when merchant counsel returns a marked-up Merchant Services Agreement (MSA). The review is owned by Commercial Legal, with additional approvals from the relevant functions where required.

```mermaid
flowchart TD
    A["Sales: enterprise deal nears signature"] --> B["Merchant counsel: returns marked-up MSA"]
    B --> C["Commercial Legal: matter enters queue"]
    C --> D["Read deal metadata, cover note and redlines"]
    D --> E["Examine original and proposed clause wording"]
    E --> F["Look up playbook position and conditions"]
    F --> G["Check definitions, related clauses and supporting documents"]
    G --> H{"Clause decision"}
    H --> I["Accept"]
    H --> J["Counter"]
    H --> K["Reject"]
    H --> L["Escalate to relevant approver"]
    I --> M["Repeat for remaining redlines"]
    J --> M
    K --> M
    L --> M
    M --> N{"Matter next step"}
    N --> O["Ready to sign"]
    N --> P["Negotiate"]
    N --> Q["Escalate"]
    O --> R["Draft 3–5 sentence deal summary"]
    P --> R
    Q --> R
    R --> S["Account executive receives update"]
```

## Pain points and opportunities

| Current activity | Pain point | Potential outcome to measure |
|---|---|---|
| Review redlines | Routine edits consume counsel's attention; material changes may be hidden | Active review time, material risk detection |
| Look up playbook | Conditional fallbacks require deal-specific checks | Consistency of clause decisions |
| Search related clauses and supporting documents | Evidence is scattered across formats; definitions and precedents can change the assessment | Evidence completeness and retrieval time |
| Determine escalation | Approval depends on policy and deal context | Correct routing, approval waiting time |
| Prepare Sales update | Manual drafting adds time and creates inconsistent visibility | Turnaround and summary usefulness |

## Discovery boundaries

- Source: Technical Challenge: Legal, pages 1–2.
- The brief describes the workflow and a senior counsel's experience. It does not establish actual measured turnaround, approval SLAs, systems, or detailed handoff mechanics.
- Validate volumes, active handling time, waiting time, rework and existing approval routes with counsel in a real discovery phase.
- The account executive update is prepared by counsel; the brief does not specify how approvals are recorded or how negotiation iterations are managed.
