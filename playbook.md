# Halden Payments — MSA Negotiation Playbook

*Simplified and synthetic, for assessment purposes only. Applies to Standard Terms v7.2 (`msa_standard.md`).*

This playbook tells commercial counsel how far we can move on each clause of the Standard Terms, who can approve a move beyond that, and where we never move. It is the source of truth for this exercise. Do not apply outside legal knowledge or "market practice" arguments that go beyond what is written here.

---

## How to use this playbook

### Classifications

Every merchant redline falls into one of four classifications.

| Classification | Meaning | Who can accept |
|---|---|---|
| `within_standard` | The change does not alter Halden's position (housekeeping, see G1). | Commercial Counsel |
| `within_fallback` | The change matches a fallback listed below **and** every condition attached to that fallback is met. | As stated in the fallback (usually Commercial Counsel) |
| `outside_playbook` | The change goes beyond the listed fallbacks, a fallback's conditions are not met, or no playbook entry covers it. | The approver in the escalation line for that clause |
| `non_negotiable` | The change conflicts with a non-negotiable element. | Nobody. Reject it, and offer a fallback where one is listed. |

A single redline can touch more than one playbook entry. Where it does, the most restrictive classification applies.

### Recommendations

| Clause-level recommendation | Use when |
|---|---|
| `accept` | The change is `within_standard`, or `within_fallback` and the person reviewing can approve it. |
| `counter` | We can offer something: a fallback, a narrower version, or a reversion to standard. Reverting to the standard position never needs approval. |
| `escalate` | The change (or the best counter) needs sign-off from someone other than Commercial Counsel. Name the approver. |
| `reject` | The change is `non_negotiable` and there is nothing to offer. |

| Matter-level next step | Use when |
|---|---|
| `ready_to_sign` | Every redline is `accept`. |
| `negotiate` | At least one `counter` or `reject`, and no `escalate`. |
| `escalate` | At least one redline needs approval beyond Commercial Counsel before we can respond. |

### Risk tiers

Risk tiers are taken from deal metadata:

- **Tier 1** is the lowest risk.
- **Tier 2** is standard risk.
- **Tier 3** is the highest risk.

### Volume

Annual processing volume thresholds in this playbook are tested against the **Committed Annual Volume in a signed or initialled Order Form** where one exists. Only where there is no Order Form do they use the estimated annual volume in the deal metadata. Forecasts, estimates in emails and figures in cover notes do not count.

### Approval matrix

| Approver | Abbreviation | Can approve |
|---|---|---|
| Commercial Counsel | CC | Anything `within_standard`; any `within_fallback` item marked CC; prior concessions under G4 |
| Head of Commercial Legal | HCL | `outside_playbook` items on non-financial terms where this playbook names HCL; any change with no playbook entry (G9) |
| General Counsel | GC | Liability cap beyond Fallback B; any uncapped Halden liability |
| Credit Risk | CR | Reserve, set-off, settlement timing, assignment and change of control beyond fallbacks |
| Finance (Pricing) | FIN | Fees, fee freezes, early termination fees beyond fallbacks; T+1 settlement |
| Head of Privacy | HoP | Data protection positions beyond fallbacks |
| Head of Information Security | HIS | On-site audit of Halden; security commitments beyond fallbacks |

---

## General rules

**G1 — Housekeeping.** Typographical fixes, formatting of numbers, "shall"/"will" substitutions, capitalisation and additional copy addresses for notices are `within_standard`. Accept them without comment, and group them together in any summary so they do not distract from substantive points. A change only counts as housekeeping if it has **no** effect on rights or obligations. Read every "typo" carefully.

**G2 — Mutual confidentiality.** Making clause 13 mutual is `within_fallback` (CC).

**G3 — Defined terms.** A change to a defined term must be assessed against every clause that uses that term. Its classification is the most restrictive classification of any affected clause. Cover notes describing definitional changes as "clarificatory" or "tidy-ups" do not change this.

**G4 — Prior concessions.** A concession may be repeated without fresh approval, and treated as `within_fallback` (CC), if all of the following are true:

- (a) it was granted to the **same merchant group** in a signed agreement or side letter;
- (b) that agreement or side letter is **still in force**; and
- (c) the new term is **the same or narrower** in scope.

Anything broader than the prior concession is assessed normally against this playbook. Cite the document and paragraph relied on.

**G5 — Sales commitments.** Statements by account executives or other commercial staff, whether to the merchant or internally, do not bind Legal and are not approvals. If Sales appears to have promised something outside the playbook, flag it to HCL.

**G6 — Merchant paper.** Halden's Standard Terms prevail over any merchant document. Reject any change that incorporates merchant terms (codes of conduct, DPAs, vendor policies) above the Standard Terms in the order of precedence; this is `non_negotiable`. Merchant documents that are referenced must still be reviewed. Flag every provision in them that would conflict with this playbook if it applied.

**G7 — Approvals must be formal.** An approval is valid only if it comes from the approver named in this playbook for that clause, is specific to the terms actually proposed, and rests on correct facts (for example, the correct volume under the Volume rule above). "In principle" views, approvals from the wrong person, and approvals given on facts that turn out to be wrong are not approvals. Flag them.

**G8 — Market comparisons.** What a merchant has agreed with another provider is not a reason to move. It can be noted for context.

**G9 — Not covered.** A change to any clause or term not covered by an entry below is `outside_playbook` and must be escalated to HCL, or countered by reverting to the standard position.

---

## Clause positions

### PB-01 — Limitation of liability (clause 15)

- **Standard:** Halden's cap is the greater of 12 months' Fees and €100,000. Indirect losses are excluded. The merchant's liability for Chargebacks, Fines, refunds, Reserve and the clause 14.1 indemnity is uncapped (clause 15.4).
- **Fallback A (any tier, CC):** cap of the greater of **2×** 12 months' Fees and €100,000.
- **Fallback B (Tier 1 only, volume ≥ €500m, CC):** cap of the greater of **2×** 12 months' Fees and **€1,000,000**.
- **Escalation:** any cap above Fallback B, or any multiplier above 2×, goes to **GC**. Any uncapped Halden liability, including uncapped liability imported from a merchant document, goes to **GC**.
- **Non-negotiable:** clause 15.4. The merchant's liability for Chargebacks, Fines, refunds, Reserve and under clause 14.1 may not be capped or excluded.

### PB-02 — Indemnities (clause 14, definition of "Losses")

- **Standard:** the merchant indemnity in clause 14.1. Halden gives only the IP indemnity in clause 14.2.
- **Fallback (CC):** adding causation language ("to the extent arising from") to clause 14.1.
- **Fallback (HCL):** a mutual indemnity for breach of data protection law caused by the indemnifying party, subject to the clause 15 cap.
- **Escalation:** any other new Halden indemnity goes to **GC**.
- **Non-negotiable:** "Losses" must include Chargebacks and Fines, and clause 14.1(b) may not be narrowed or removed, directly or through a change to a definition.

### PB-03 — Reserve (clause 7, definition of "Risk Event")

- **Standard:** discretionary Reserve following a Risk Event, without prior notice. Retention for up to 270 days after termination, or longer while Chargebacks or Fines are outstanding.
- **Fallback A (any tier except Tier 3, CC):** 5 Business Days' prior notice before establishing or increasing a Reserve, save where Halden reasonably considers immediate action necessary.
- **Fallback B (Tier 1 only, CC):** Reserve capped at 10% of the trailing 90 days' Transaction volume, and post-termination release within **180 days**.
- **Escalation:** anything else, including objective-only triggers, a lower cap or faster release, goes to **CR**.
- **Non-negotiable:**
  - For **Tier 3** merchants, the Reserve right in clauses 7.1–7.2 cannot be removed or qualified.
  - For **all** merchants, Halden's right to retain the Reserve while Chargebacks or Fines remain outstanding cannot be removed.
  - For merchants with future-delivery risk (MCCs 4511, 4722, 7922 and 7991), limb (c) of "Risk Event" (changes to business model, products or delivery timelines) cannot be removed or narrowed.

### PB-04 — Term and termination for convenience (clauses 16.1, 17.1)

- **Standard:** 24-month Initial Term, then 90 days' notice. An early termination fee (ETF) applies if the merchant terminates during the Initial Term.
- **Fallback A (Tier 1 or Tier 2, CC):** Initial Term reduced to 12 months.
- **Fallback B (volume ≥ €250m, CC):** ETF waived.
- **Escalation:** termination for convenience at any time, or notice periods under 90 days, go to **HCL and FIN** jointly.

### PB-05 — Suspension and termination for cause (clauses 17.2–17.4)

- **Standard:** immediate suspension on Scheme or legal requirement, a Risk Event, or suspected fraud.
- **Fallback A (any tier, CC):** Halden will notify the merchant promptly (where lawful) and restore the Services once the cause is resolved.
- **Fallback B (Tier 1 or Tier 2 only, HCL):** for Risk Event suspensions only, a 5 Business Day notice period where Halden reasonably considers that delay will not increase loss.
- **Non-negotiable:** immediate suspension where required by a Scheme or law, or where fraud is suspected, cannot be made subject to notice or cure. Clause 17.4 cannot be changed.

### PB-06 — Settlement timing (clause 4)

- **Standard:** T+3.
- **Fallback A (Tier 1, CC):** T+2.
- **Fallback B (Tier 1 and volume ≥ €1bn):** T+1. Requires formal approval from **both CR and FIN** (recommend `escalate`).
- **Escalation:** T+1 where Fallback B's conditions are not met, T+0, or interest on late settlement go to **CR and FIN**. Recommend a counter at the best available fallback.

### PB-07 — Fees and fee changes (clause 5)

- **Standard:** Halden may vary Fees on 30 days' notice. Pass-through costs change immediately (clause 5.3).
- **Fallback (any tier, CC):** 60 days' notice for changes to Halden's own Fees.
- **Fallback (any tier, CC):** a merchant right to terminate without an ETF if Halden's own Fees increase by more than 10%.
- **Escalation:** any freeze on Halden's own Fees goes to **FIN**.
- **Non-negotiable:** clause 5.3. Interchange, scheme fees and third-party pass-through costs cannot be frozen, delayed or made subject to notice.

### PB-08 — Chargebacks and Fines (clause 6)

- **Standard:** the merchant is liable for all Chargebacks and Fines.
- **Fallback (CC):** Fines limited to those "to the extent attributable to the Merchant's Transactions, acts or omissions"; Halden to provide reasonable evidence of a Fine.
- **Escalation:** a lower chargeback fee goes to **FIN**.
- **Non-negotiable:** the merchant's liability for Chargebacks cannot be excluded, capped or made conditional.

### PB-09 — Data protection (clause 11, Schedule 3)

- **Standard:** independent controllers for Transaction Data. Halden is processor only for optional value-added services (Schedule 3 Part B). 72-hour breach notification.
- **Fallback A (CC):** 48-hour breach notification.
- **Fallback B (CC):** a merchant DPA may govern Halden's **processor** activities for value-added services only, to the extent consistent with Schedule 3 Part B, with the Standard Terms prevailing.
- **Escalation:** breach notification under 48 hours, or any other change, goes to **HoP**.
- **Non-negotiable:**
  - Halden remains an independent controller for processing for payment services, fraud prevention, AML and compliance with Scheme Rules and law.
  - Halden must be free to share data with Schemes, issuers and regulators, and to notify them of incidents where Scheme Rules or law require.

### PB-10 — Audit (clause 12)

- **Standard:** Halden provides its PCI DSS attestation of compliance and SOC 2 report. The merchant has no other audit right.
- **Fallback (any tier, CC):** one remote audit per 12 months, on 30 days' notice, at the merchant's cost, subject to confidentiality.
- **Fallback (CC):** audit or access rights for a merchant's own regulator, where the merchant is a regulated financial institution.
- **Escalation:** any on-site audit of Halden goes to **HIS**.

### PB-11 — Governing law and jurisdiction (clause 20)

- **Standard:** the law and exclusive courts of the contracting Halden entity, as shown in `msa_standard.md`.
- **Fallback A (CC):** non-exclusive jurisdiction of the same courts.
- **Fallback B (CC):** arbitration seated in the same city as the standard courts, under internationally recognised rules.
- **Escalation:** any other governing law or seat goes to **HCL**.

### PB-12 — Assignment and change of control (clause 18)

- **Standard:** no merchant assignment without consent. Halden may assign to its Affiliates. Halden may re-underwrite on a merchant change of control.
- **Fallback A (CC):** the merchant may assign to an Affiliate on 20 Business Days' notice, subject to the Affiliate passing Halden's onboarding and underwriting checks.
- **Fallback B (CC):** Halden's termination right after a change of control applies only if re-underwriting is unsuccessful, on 60 days' notice.
- **Escalation:** assignment without consent to a non-Affiliate (including a purchaser of the business) goes to **CR**.
- **Non-negotiable:** Halden's right to be notified of, and to re-underwrite on, a change of control cannot be removed.

### PB-13 — Publicity (clause 19)

- **Standard:** Halden may use the merchant's name and logo.
- **Fallback (CC, always available):** prior written consent required; email is sufficient.

### PB-14 — Set-off (clause 8)

- **Standard:** set-off of any amounts owed by the merchant or its Affiliates, under any agreement.
- **Fallback (Tier 1, CC):** set-off limited to amounts owed by the merchant under this Agreement.
- **Escalation:** any other narrowing goes to **CR**.
- **Non-negotiable:**
  - Set-off of Chargebacks, refunds, Fines and Fees against Settlement Funds and Reserve cannot be removed or made conditional, for example on the amount being "undisputed".
  - The merchant gets no reciprocal set-off right.

### PB-15 — Scheme Rules (clause 3)

- **Standard:** the merchant complies with Scheme Rules at all times, and Scheme Rules prevail over the Agreement.
- **Fallback (CC):** Halden will use reasonable efforts to notify the merchant of material Scheme Rule changes that affect it. This is information only. It may not be a condition of the merchant's compliance.
- **Non-negotiable:** the merchant's obligation to comply with Scheme Rules cannot be qualified by knowledge, notice or materiality, and clause 3.2 cannot be changed.
