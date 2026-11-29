# Dataset inventory

The inventory script measures every file referenced by the supplied manifest. It can also inspect a single external matter or an array of matters; it does not use merchant names, expected answers, OCR or an LLM.

```bash
.venv/bin/python scripts/inventory.py \
  --manifest matters.json \
  --input-root . \
  --output-dir var/inventory
```

The default output directory is ignored by Git. `inventory.json` contains corpus totals and per-file details; `inventory.csv` contains one row per distinct referenced filename, retaining all referencing matter/document IDs. Repeated references to the same filename count once in file totals. Missing and unreadable files are reported explicitly and produce a nonzero exit status. The script leaves originals unchanged.

## Measured supplied corpus

Generated from the complete supplied manifest on 29 November 2026. These are properties of this exercise, not estimates for a wider legal workload.

| Measure | Observed |
|---|---|
| Matters / tracker redlines | 8 / 48; one matter has no files |
| Referenced filenames | 20; all readable |
| Declared formats | 7 DOCX, 7 text PDFs, 1 scanned PDF, 5 images |
| Total / smallest / largest file | 1,198,835 / 2,392 / 850,119 bytes |
| PDF pages | 28 across 8 PDFs; 1–11 pages per file |
| Native PDF text | 20 pages have extractable text; 8 have none |
| Image dimensions | Width 1,100 px; height 640–720 px |
| Main-document Word revisions | 55 insertion elements, 51 deletion elements; 42 changed paragraphs |
| Word saved-page metadata | Absent in all seven DOCX files |

Revision elements and changed paragraphs are different measures. The 42 changed Word paragraphs plus seven tracker-only entries in the matter without files give 49 review items in this supplied pack. The engine still reconciles each actual markup with its tracker; the inventory does not assess legal meaning or establish amendment completeness for another corpus. Saved Word page metadata, when present, is not a rendered page count. Native-text presence does not prove useful extraction or OCR accuracy.

## Selected source observations

These examples were inspected to inform the workflow. They are deliberately selected cases, not a statistically representative sample or evidence of their prevalence elsewhere. For a larger corpus, use the generated format, length, revision and failure metrics to choose cases for closer review, and record why each was selected.

| Observed example | Implication for the approach |
|---|---|
| Kestrel’s markup contains a clause 8.1 amendment absent from its tracker. | Parse tracked changes before assessment and surface reconciliation differences. |
| Quillstone’s signed agreement has no native PDF text; the side letter is on page 8. | Use OCR, retain page references and let counsel inspect the signed original beside extracted text. |
| Northmere’s initialled Order Form distinguishes committed volume from the larger forecast. | Preserve the source label attached to a numeric value; a nearby forecast is not eligibility evidence. |
| The pack includes informal screenshots, a long merchant DPA and one matter without attachments. | Distinguish source authority from file format, retain cross-document context and treat a legitimate empty file list differently from missing references. |

Full-corpus measurements should be regenerated from the script when inputs change. Wider claims about frequency, time saved or risk reduction need a separately defined corpus and evaluation. [Dataset conventions](../dataset.md) govern source authority; the [playbook](../../playbook.md) governs negotiation positions.
