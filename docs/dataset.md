# Legal Technical Challenge: Dataset

This pack contains everything referenced in the challenge brief. All companies, people, email addresses, terms and documents are **fictional**. The acquirer in this dataset is **Halden Payments**, a fictional payments company with three contracting entities:

- Halden Payments UK Ltd
- Halden Payments Europe B.V.
- Halden Payments US, Inc.

Treat **4 November 2026** as "today" for any date reasoning (for example, whether an agreement is still in force).

## Contents

| File | Contents |
|---|---|
| [matters.json](../matters.json) | 8 negotiation matters; schema below |
| [msa_standard.md](../msa_standard.md) | Halden Standard Terms v7.2, the baseline for every markup |
| [playbook.md](../playbook.md) | 15 clause areas, general rules G1–G9 and the approval matrix |
| [data/](../data/) | 20 files referenced by the matters |
| [Dataset conventions](dataset.md) | This document, adapted from the supplied dataset README |

For measured file sizes, page counts, format ranges and matter coverage, see the [discovery inventory](discovery/data-inventory.md).

## matters.json schema

A JSON array. Each element is one matter:

```jsonc
{
  "matter_id": "M-002",
  "received_date": "2026-10-30",            // date the merchant's markup arrived
  "merchant": {
    "legal_name": "Velora Travel Group B.V.",
    "group": "Velora Travel Group B.V.",      // ultimate parent / group; relevant to playbook rule G4
    "segment": "Travel",
    "mcc": "4722",                           // merchant category code
    "mcc_description": "Travel agencies and tour operators",
    "region": "EU",                          // UK | EU | US
    "risk_tier": 2                           // 1 = lowest risk, 3 = highest
  },
  "deal": {
    "halden_entity": "Halden Payments Europe B.V.",
    "estimated_annual_volume_eur": 340000000, // Sales estimate; see the playbook's Volume rule
    "estimated_annual_fees_eur": 910000,
    "deal_stage": "Contract negotiation",
    "target_signature_date": "2026-11-27",
    "account_executive": "Tom Ellery",
    "order_form_status": "Not yet issued",    // if an Order Form exists, it is in documents[]
    "msa_version": "7.2"
  },
  "merchant_counsel": { "firm": "...", "name": "..." },
  "cover_note": "...",                       // merchant counsel's own summary of their changes
  "redlines": [
    {
      "redline_id": "M-002-R1",
      "clause_ref": "1.5",                   // matches clause numbering in msa_standard.md
      "clause_title": "Definitions",
      "original_text": "...",                // clause text as in the Standard Terms
      "proposed_text": "..."                 // clause text as the merchant proposes it
    }
  ],
  "documents": [
    {
      "document_id": "D-002-01",
      "filename": "data/M-002_Velora_MSA_markup.docx",
      "type": "docx",                        // docx | pdf | pdf_scanned | image
      "description": "..."                   // Sales Ops' description at upload; may be incomplete
    }
  ]
}
```

## Things to know about the data

- **The `redlines` array was transcribed by hand.** Sales Ops copy each change from the merchant's markup into the tracker. Where a tracked-changes DOCX is provided, **the DOCX is the authoritative record of what the merchant changed**, and the tracker may not match it.
- **Cover notes are written by the merchant's lawyers.** They are advocacy, not a neutral summary.
- **Document types:**
  - `docx`: a full copy of the Standard Terms with the merchant's changes as Word tracked changes (`w:ins` / `w:del`), attributed to the merchant's counsel.
  - `pdf`: a text PDF with an extractable text layer.
  - `pdf_scanned`: an image-only PDF with no text layer. You will need OCR or a vision model.
  - `image`: a PNG screenshot of an email, chat message or web portal.
- **Not every document is relevant.** Some are supplied for context and do not change the analysis. Some change it significantly.
- One matter has no supporting documents.
- **Amounts are in EUR.** Volume thresholds in the playbook are in EUR.
- **Clause numbering** is identical across `msa_standard.md`, the `redlines` and the DOCX markups. Governing law in clause 20.1 is filled in per contracting entity, as shown in the table in `msa_standard.md`.
