---
name: document-intelligence
description: Extracts Word revisions and links evidence to its source location. Use when preparing amendments and supporting files for review.
---

# Document intelligence

Capture amendments, supporting evidence and extraction gaps.

- Call: `extract_matter(matter, input_root, cache_dir)`.
- Input: `MatterInput`, source directory and extraction cache directory.
- Output: `ExtractionResult`: amendments, located evidence, document outcomes and extraction gaps.
- Method: read Word revision XML; use Docling for PDF/image text and OCR; reconcile against the tracker.
- Preserve originals, revision metadata and unsupported-structure warnings. Missing evidence must remain visible.
