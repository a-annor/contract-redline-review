# Discovery | Commercial Legal redline review

## 1. Business context

Commercial Legal supports enterprise merchant negotiations by reviewing proposed amendments to the standard Merchant Services Agreement (MSA).

Counsel assesses each amendment against the internal negotiation playbook, considers supporting evidence, determines the appropriate contractual position and communicates the deal status to Sales.

## 2. Current performance

| Metric | Current state | Desired state |
|---|---|---|
| Markup turnaround | Approximately one week | One day |

Source: Senior Commercial Counsel, technical challenge brief.

## 3. As-is process

```mermaid
flowchart TD
    A["Merchant returns marked-up MSA"] --> B["Matter enters Commercial Legal queue"]
    B --> C["1. Look up playbook position for each affected clause"]
    C -.- C1["Pain point: Repeated policy checks
    Risk: HIGH | Time: HIGH"]
    C --> D["2. Assess each redline against the playbook, related clauses and supporting evidence"]
    D -.- D1["Pain point: Volume of routine redlines
    Risk: LOW | Time: HIGH"]
    D -.- D2["Pain point: Hidden material changes
    Risk: HIGH | Time: HIGH"]
    D -.- D3["Pain point: Locating previous concessions
    Risk: HIGH | Time: HIGH"]
    D -.- D4["Pain point: Conflicting information
    Risk: HIGH | Time: MEDIUM"]
    D --> E["3. Write a 3–5 sentence deal summary"]
    E -.- E1["Pain point: Manual summary drafting
    Risk: LOW | Time: LOW"]
    E --> F{"4. Flag recommended next step"}
    F --> G["ready_to_sign
    All changes acceptable"]
    F --> H["negotiate
    Counter-positions to send back"]
    F --> I["escalate
    Sign-off beyond Legal required"]
    I -.- I1["Pain point: Identifying required approvals
    Risk: MEDIUM | Time: MEDIUM"]
    G --> J["Communicate deal status to account executive"]
    H --> J
    I --> J

    classDef high fill:#fee2e2,stroke:#dc2626,color:#7f1d1d
    classDef medium fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef low fill:#dcfce7,stroke:#16a34a,color:#14532d
    class C1,D2,D3,D4 high
    class D1,I1 medium
    class E1 low
```

## 4. Pain point assessment

Risk refers to the potential consequences of an incorrect or incomplete review. Time refers to the relative manual effort involved.

| Pain point | Risk severity and rationale | Time burden and rationale |
|---|---|---|
| Hidden material changes | **High:** Subtle amendments may remove financial protections or alter obligations across multiple clauses. | **High:** Requires examining the wider contractual implications of individual changes. |
| Repeated playbook checks | **High:** Incorrect interpretation of conditions may result in inappropriate concessions. | **High:** Counsel must check the relevant position and eligibility conditions for each affected clause. |
| Locating previous concessions | **High:** Overlooking a prior concession may lead to an incorrect negotiation position. | **High:** Requires searching agreements, identifying relevant wording and verifying applicability. |
| Reconciling conflicting information | **High:** Cover notes and tracker entries may misrepresent the actual contractual changes. | **Medium:** Discrepancies require additional investigation. |
| Volume of routine redlines | **Low:** Routine amendments are generally low risk, although they divert attention from material changes. | **High:** Approximately half of all redlines are described as routine, yet they still require review. |
| Identifying required approvals | **Medium:** Incorrect routing may delay decisions or leave required approvals outstanding. | **Medium:** Requires identifying appropriate decision owners and coordinating sign-off. |
| Preparing Sales updates | **Low:** Inaccurate summaries may create confusion over deal status. | **Low:** One short summary is prepared per matter using the completed review. |

Ratings are qualitative assessments based on the challenge brief.

## 5. Business objective

Reduce markup turnaround from approximately one week towards one day, while maintaining the quality, consistency and accountability of legal decisions.
