# Dataset inventory

The inventory script measures files referenced in a manifest. It accepts one matter or a list of matters.

```bash
.venv/bin/python scripts/inventory.py \
  --manifest matters.json \
  --input-root . \
  --output-dir var/inventory
```

The JSON report lists totals, metrics per matter and one entry per filename with its linked matter and document IDs. Missing or unreadable files appear in the report and cause a nonzero exit status.

## What a review uses

| Input | Format | Use in the workflow |
|---|---|---|
| Deal details | Structured JSON fields for merchant, deal and counsel | Prefill the matter and supply context such as region and risk tier. |
| Cover note | Free text in the matter record | Capture merchant counsel’s explanation of the proposed changes. |
| Amendment tracker | List of clause references and original and proposed wording in JSON | Reconcile tracker entries with Word revisions when a markup is available. |
| Markup and supporting evidence | Word, PDFs and screenshots | Extract tracked changes from Word. Read embedded PDF text and apply OCR to scans and screenshots. |
| Shared references | Standard MSA and negotiation playbook in Markdown | Provide the baseline wording, fallbacks and approval rules. |

## Supplied dataset

Measured on 29 November 2026 using the full supplied manifest.

| Measure | Observed |
|---|---|
| Matter records | 8 cover notes and 48 tracker entries across 8 matters |
| Attachments per matter | 0–3. One matter has zero, one has two and six have three. |
| Referenced filenames | 20; all readable |
| Total attachment size | 1.14 MiB across the pack. Up to 840 KiB per matter. |
| Word markups | 7 DOCX files, 7.3–7.5 KiB each |
| PDFs | 8 files, 2.3–830.2 KiB and 1–11 pages per file |
| PDF text coverage | 28 pages. Twenty have embedded text and eight are in one scan. |
| Screenshots | 5 PNGs, 43.1–57.7 KiB each |
| Image dimensions | Width 1,100 px; height 640–720 px |
| Main-document Word revisions | 55 insertion elements, 51 deletion elements; 42 changed paragraphs |
| Word saved-page metadata | Absent in all seven DOCX files |

The 42 changed Word paragraphs and seven tracker entries from the matter with no attachments give 49 review items. The report counts Word revisions in the document XML and reads saved page counts where available. PDF text coverage comes from the embedded text layer.

## Selected source observations

| Observed example | Implication for the approach |
|---|---|
| Kestrel’s markup contains a clause 8.1 amendment absent from its tracker. | Parse tracked changes before assessment and surface reconciliation differences. |
| Quillstone’s signed agreement is a scan, with a side letter on page 8. | Use OCR and preserve page links so counsel can check the original. |
| Northmere’s initialled Order Form lists committed volume and a higher forecast. | Use the labelled commitment when checking volume eligibility. |
| The pack includes informal screenshots, a merchant DPA and one matter without attachments. | Check source authority, retain related terms and flag missing referenced files. |

Rerun the inventory when the manifest or source files change. See the [dataset conventions](../dataset.md) and [playbook](../../playbook.md) for review rules.
