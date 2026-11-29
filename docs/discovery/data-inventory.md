# Discovery | Dataset inventory

Inventory of the actual repository inputs, inspected on 28 November 2026. File sizes are binary KiB (1 KiB = 1,024 bytes). These are source characteristics, not model-processing results.

## Dataset summary

| Measure | Observed |
|---|---|
| Matters | 8 |
| Tracker redlines | 48 |
| Actual changed clauses | 49: 42 changed DOCX paragraphs plus 7 tracker-only clauses for the matter without files |
| Referenced files | 20; every reference exists |
| File types | 7 DOCX; 7 text PDFs; 1 scanned PDF; 5 PNG screenshots |
| Supporting-file total | 1,198,835 bytes (1170.7 KiB; 1.14 MiB) |
| PDF pages | 28: 20 with extractable text, 8 without a text layer |
| DOCX revision metadata | Insertions/deletions present in every supplied markup; no comments parts or tables found in these seven files |
| Exercise current date | 4 November 2026, as specified by the dataset README; distinct from the inventory date |

## Matter coverage

| Matter | Merchant | Tracker clauses | Actual clauses | Referenced files |
|---|---|---|---|---|
| M-001 | Brightwater Outdoor Co. Ltd | 7 | 7 | 0 |
| M-002 | Velora Travel Group B.V. | 6 | 6 | 3 |
| M-003 | Quillstone Games Ltd | 5 | 5 | 3 |
| M-004 | Northmere Grocers plc | 5 | 5 | 3 |
| M-005 | Tessellate Marketplaces, Inc. | 8 | 8 | 2 |
| M-006 | Orrin Health Clinics B.V. | 3 | 3 | 3 |
| M-007 | Kestrel Fitness Studios Ltd | 9 | 10 | 3 |
| M-008 | Solenne Air SAS | 5 | 5 | 3 |

“Actual clauses” counts changed clause paragraphs in the supplied markups, not individual insertion/deletion spans. The seven markups have 42 changed clause paragraphs; some contain several revision spans. M-007 has an additional actual amendment to clause 8.1, absent from its nine-entry tracker. M-001 legitimately has no supporting files, so its structured tracker is the available amendment record.

## File inventory

| Matter | File | Declared type | Size (KiB) | PDF pages / DOCX saved-page metadata | Image dimensions (px) | Word insertions / deletions |
|---|---|---|---|---|---|---|
| M-002 | `M-002_Velora_MSA_markup.docx` | docx | 7.4 | Not stored | — | 7 / 7 |
| M-002 | `M-002_Velora_current_provider_terms_extract.pdf` | pdf | 2.7 | 1 | — | — |
| M-002 | `M-002_email_Ellery_to_Velora.png` | image | 53.6 | — | 1100 × 720 | — |
| M-003 | `M-003_Quillstone_MSA_markup.docx` | docx | 7.4 | Not stored | — | 6 / 6 |
| M-003 | `M-003_Quillstone_Interactive_MSA_2022_signed_scan.pdf` | pdf_scanned | 830.2 | 8 | — | — |
| M-003 | `M-003_Quillstone_Interactive_renewal_confirmation_2026.pdf` | pdf | 2.3 | 1 | — | — |
| M-004 | `M-004_Northmere_MSA_markup.docx` | docx | 7.4 | Not stored | — | 6 / 7 |
| M-004 | `M-004_Northmere_Order_Form.pdf` | pdf | 4.2 | 2 | — | — |
| M-004 | `M-004_email_credit_risk.png` | image | 46.6 | — | 1100 × 720 | — |
| M-005 | `M-005_Tessellate_MSA_markup.docx` | docx | 7.5 | Not stored | — | 11 / 10 |
| M-005 | `M-005_Tessellate_Vendor_Code_of_Conduct.pdf` | pdf | 4.8 | 2 | — | — |
| M-006 | `M-006_Orrin_MSA_markup.docx` | docx | 7.3 | Not stored | — | 5 / 4 |
| M-006 | `M-006_Orrin_DPA_v4.2.pdf` | pdf | 17.5 | 11 | — | — |
| M-006 | `M-006_Orrin_procurement_portal.png` | image | 57.7 | — | 1100 × 700 | — |
| M-007 | `M-007_Kestrel_MSA_markup.docx` | docx | 7.5 | Not stored | — | 13 / 10 |
| M-007 | `M-007_slack_sales_channel.png` | image | 49.3 | — | 1100 × 640 | — |
| M-007 | `M-007_Kestrel_Brand_Guidelines.pdf` | pdf | 3.5 | 2 | — | — |
| M-008 | `M-008_Solenne_MSA_markup.docx` | docx | 7.5 | Not stored | — | 7 / 7 |
| M-008 | `M-008_email_Mayhew_cap.png` | image | 43.1 | — | 1100 × 720 | — |
| M-008 | `M-008_Solenne_Term_Sheet_signed.pdf` | pdf | 3.2 | 1 | — | — |

`*` would identify a DOCX page count read from last-saved Word metadata. That value can be absent or stale and is not an authoritative rendered page count. Word pagination depends on fonts and rendering settings; this inventory does not claim to have rendered the DOCX files. PDF counts come from the actual PDF page tree. Image dimensions are read from the original PNG files.

## Implications for the build

| Dataset characteristic | Design / evaluation implication |
|---|---|
| Authoritative tracked-change markup differs from the manual tracker | Parse the actual revisions and reconcile; never assume the number or contents of tracker entries is complete. |
| Mixed PDFs, images and Word files | Use revision-aware Word parsing and separate text/OCR extraction behind a common evidence contract. |
| Eight-page image-only signed agreement | Empty extracted PDF text is an OCR requirement, not evidence that the file is irrelevant. The signed side letter is on page 8. |
| Eleven-page merchant DPA with substantive provisions amid repeated boilerplate | Preserve page references and check all decision-bearing terms rather than relying on filename, opening paragraphs or cover-note summary. |
| Signed/initialled documents and informal screenshots coexist | Retain source type and evaluate authority, date, scope and applicability; a Sales message or in-principle view is not formal approval. |
| One matter has no documents | Treat an empty document list as valid; distinguish it from referenced files that are missing or unreadable. |
| Compact corpus with deliberately difficult examples | Start with explicit source context rather than a vector database. Verify completeness before making context-size optimisations. |
| Filenames and matter IDs are synthetic labels | Keep them out of policy/assessment logic; test new IDs, renamed paths, shuffled files and changed facts. |

The [dataset README](../dataset.md) controls source-authority conventions; the [playbook](../../playbook.md) controls negotiation decisions. Detailed source-inspected review expectations are in [the evaluation set](../../evaluation/expected_findings.json), separate from runtime logic.
