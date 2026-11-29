---
name: document-intelligence
description: Extracts Word revisions and located evidence from contract documents. Use when preparing amendments and supporting sources for review; it does not assess legal acceptability.
---

# Document intelligence

Capture actual amendments and source evidence without deciding whether terms are acceptable.

- Call: `extract_matter(matter, input_root, cache_dir)`.
- Input: `MatterInput`, source directory and extraction cache directory.
- Output: `ExtractionResult`: amendments, located evidence, document outcomes and extraction gaps.
- Method: read Word revision XML; use Docling for PDF/image text and OCR; reconcile against the tracker.
- Preserve originals, revision metadata and unsupported-structure warnings. Missing evidence must remain visible.
- No generative model, database or user approval is required. Policy acceptance belongs to matter assessment.
