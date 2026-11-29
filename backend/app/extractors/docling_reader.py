"""Page-level PDF/image extraction through Docling, with content-hash caching."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

CACHE_VERSION = "docling-pages-v2"


@lru_cache(maxsize=2)
def _converter(force_ocr: bool):
    # Lazy imports keep Word-only ingestion usable without loading OCR models.
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    options = PdfPipelineOptions()
    options.do_ocr = True
    options.do_table_structure = True
    options.ocr_options = RapidOcrOptions(force_full_page_ocr=force_ocr)
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.IMAGE],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
        },
    )


def extract_pages(path: Path, cache_dir: Path, *, force_ocr: bool = False) -> dict:
    """Return actual extracted page text and item locations, never invented quotes.

    OCR is enabled for every PDF so incorrectly labelled scans are still read.
    Explicit scans/images request full-page OCR. Failures are not cached, allowing
    retry after a model download or dependency problem is fixed.
    """
    model_root = cache_dir.parent / "models"
    os.environ.setdefault("HF_HOME", str(model_root / "huggingface"))
    os.environ.setdefault("TORCH_HOME", str(model_root / "torch"))
    try:
        version = importlib.metadata.version("docling")
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError("Docling is not installed. Install the document dependencies and retry.") from exc
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cache_key = hashlib.sha256(f"{CACHE_VERSION}:{version}:{force_ocr}:{digest}".encode()).hexdigest()
    cache_path = cache_dir / f"{cache_key}.json"
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text())
        except (OSError, json.JSONDecodeError):
            pass

    result = _converter(force_ocr).convert(path, raises_on_error=False)
    status = getattr(result.status, "value", str(result.status))
    if status not in {"success", "partial_success"}:
        raise RuntimeError(f"Docling conversion did not succeed ({status}). Check local OCR models and retry.")
    document = result.document
    by_page: dict[int, list[dict]] = {}
    seen: set[tuple[int, str]] = set()
    for item, _level in document.iterate_items():
        label = getattr(getattr(item, "label", None), "value", "text")
        text = getattr(item, "text", "")
        if not text and label == "table" and hasattr(item, "export_to_markdown"):
            text = item.export_to_markdown(doc=document)
        if not text or not text.strip():
            continue
        provenances = getattr(item, "prov", [])
        if not provenances:
            provenances = [None]
        for provenance in provenances:
            page = getattr(provenance, "page_no", 1)
            marker = (page, text)
            if marker in seen:
                continue
            seen.add(marker)
            bbox = getattr(provenance, "bbox", None)
            by_page.setdefault(page, []).append({
                "text": text.strip(),
                "label": label,
                "bbox": bbox.model_dump(mode="json") if bbox is not None else None,
            })
    # Explicit empty page entries expose extraction gaps rather than omitting them.
    for page_no in getattr(document, "pages", {}):
        by_page.setdefault(int(page_no), [])
    if not by_page:
        by_page[1] = []
    output = {
        "content_hash": digest,
        "engine": f"Docling {version}",
        "method": "docling_ocr" if force_ocr else "docling_text_with_ocr",
        "status": status,
        "pages": [
            {"page": page, "text": "\n".join(item["text"] for item in items), "items": items}
            for page, items in sorted(by_page.items())
        ],
    }
    if all(page["text"].strip() for page in output["pages"]) and status == "success":
        cache_dir.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(mode="w", dir=cache_dir, suffix=".tmp", delete=False) as handle:
            json.dump(output, handle, ensure_ascii=False)
            temporary = Path(handle.name)
        os.replace(temporary, cache_path)
    return output
