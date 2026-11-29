"""Document intelligence: evidence capture and tracker reconciliation.

The same function serves demo records and external manifests. It never decides
whether a contractual change is acceptable; that belongs to matter assessment.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..extractors.docling_reader import extract_pages
from ..extractors.word import CLAUSE, parse_docx, without_clause_label
from ..models import (
    Amendment, DocumentInput, DocumentManifest, Evidence, ExtractionResult, MatterInput,
    ProcessingIssue, Revision,
)

WORD_CACHE_VERSION = "word-revisions-v2"
UPLOADED_SOURCE_PREFIX = 'uploaded'
SUPPORTED_IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}


def _hash(value: str | bytes) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def _id(prefix: str, *parts: str) -> str:
    return prefix + "-" + _hash("\x00".join(parts))[:20]


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _flatten(value: dict[str, Any], prefix: str = ""):
    for name, item in value.items():
        key = f"{prefix}.{name}" if prefix else name
        if isinstance(item, dict):
            yield from _flatten(item, key)
        else:
            yield key, json.dumps(item, ensure_ascii=False) if not isinstance(item, str) else item


def _evidence(source_id: str, name: str, locator: str, text: str, kind: str,
              digest: str, *, filename: str | None = None, page: int | None = None,
              method: str = "native", pdf_box: dict | None = None,
              section_heading: bool = False) -> Evidence:
    origin = pdf_box.get("coord_origin") if pdf_box else None
    bounds = [pdf_box[key] for key in ("l", "t", "r", "b")] if origin in {"TOPLEFT", "BOTTOMLEFT"} else None
    return Evidence(
        id=_id("e", source_id, digest, locator, text), source_id=source_id,
        source_name=name, locator=locator, text=text, kind=kind,
        source_hash=digest, filename=filename, page=page, extraction_method=method,
        bbox=bounds, bbox_origin=origin if bounds is not None else None,
        section_heading=section_heading,
    )


def _issue(source_id: str, message: str, *, blocking: bool = True) -> ProcessingIssue:
    return ProcessingIssue(id=_id("issue", source_id, message), source_id=source_id,
                           message=message, blocking=blocking)


def resolve_source(input_root: Path, filename: str) -> Path:
    """Reject absolute paths, traversal and symlinks that escape the input root."""
    supplied = Path(filename)
    if supplied.is_absolute() or ".." in supplied.parts:
        raise ValueError("Source path must be relative to the configured input directory")
    root = input_root.resolve()
    resolved = (root / supplied).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("Source path escapes the configured input directory")
    if not resolved.is_file():
        raise ValueError("Referenced source file is missing")
    if resolved.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("Source exceeds the 50 MB extraction limit")
    return resolved


def resolve_run_source(input_root: Path, filename: str, uploads_root: Path | None = None,
                       run_id: str | None = None) -> Path:
    """Resolve an attached upload within its run, or a supplied file in the input directory."""
    parts = Path(filename).parts
    if parts[:1] == (UPLOADED_SOURCE_PREFIX,) and uploads_root is not None:
        if not run_id or len(parts) < 3:
            raise ValueError('Uploaded source is unavailable for this run')
        return resolve_source(uploads_root / run_id, Path(*parts[1:]).as_posix())
    path = resolve_source(input_root, filename)
    if uploads_root is not None and path.is_relative_to(uploads_root.resolve()):
        raise ValueError('Uploaded sources must be attached to this run')
    return path


def _is_markup(document: DocumentInput) -> bool:
    # Purpose and format are separate: historical Word revisions stay evidence.
    return document.role == "markup" or (
        document.role is None and document.bucket in {None, "redlines"}
    )


def _read_word(path: Path, digest: str, cache_dir: Path) -> dict:
    key = _id(WORD_CACHE_VERSION, digest)
    cache_path = cache_dir / f"{key}.json"
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text())
        except (OSError, json.JSONDecodeError):
            pass
    parsed = parse_docx(path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Each run writes identical content for this key. Replacement avoids a partial
    # cache entry being mistaken for a successfully extracted document.
    import os
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w", dir=cache_dir, suffix=".tmp", delete=False) as handle:
        json.dump(parsed, handle, ensure_ascii=False)
        temp_path = Path(handle.name)
    os.replace(temp_path, cache_path)
    return parsed


def extract_matter(matter: MatterInput, input_root: Path, cache_dir: Path,
                   uploads_root: Path | None = None, run_id: str | None = None) -> ExtractionResult:
    """Capture source evidence and actual amendments, with explicit processing gaps."""
    output = ExtractionResult()
    metadata = matter.model_dump(exclude={"documents", "redlines", "cover_note", "other_context", "metadata_source"})
    metadata_hash = _hash(json.dumps(metadata, sort_keys=True, ensure_ascii=False))
    for key, value in _flatten(metadata):
        output.evidence.append(_evidence("metadata", matter.metadata_source, key, value,
                                         "metadata", metadata_hash))
    for key, title, text in (
        ("cover_note", "Merchant counsel cover note", matter.cover_note),
        ("other_context", "User-supplied other context", matter.other_context),
    ):
        if text.strip():
            output.evidence.append(_evidence(key, f"{matter.metadata_source}: {title}", key, text, "context", _hash(text)))

    tracker_by_clause: dict[str, list] = {}
    for redline in matter.redlines:
        tracker_by_clause.setdefault(redline.clause_ref, []).append(redline)
    tracker_evidence: dict[str, list[str]] = {}
    for redline in matter.redlines:
        digest = _hash(redline.model_dump_json())
        ids = []
        for view in ("original", "proposed"):
            evidence = _evidence("tracker", f"{matter.metadata_source}: redline tracker",
                                 f"{redline.redline_id}, clause {redline.clause_ref}, {view}",
                                 getattr(redline, f"{view}_text"), "tracker", digest)
            output.evidence.append(evidence)
            ids.append(evidence.id)
        tracker_evidence[redline.redline_id] = ids

    source_ids = [doc.document_id for doc in matter.documents]
    if len(source_ids) != len(set(source_ids)):
        output.issues.append(_issue("manifest", "Document IDs must be unique within a matter"))
        return output

    actual_amendments: list[Amendment] = []
    authoritative_word_found = False
    for document in matter.documents:
        manifest = DocumentManifest(id=document.document_id, filename=document.filename,
                                    type=document.type, status="processing")
        output.documents.append(manifest)
        try:
            path = resolve_run_source(input_root, document.filename, uploads_root, run_id)
            digest = _hash(path.read_bytes())
            manifest.source_hash = digest
            if document.type == "docx":
                if path.suffix.lower() != ".docx":
                    raise ValueError("Declared DOCX source must have a .docx extension")
                parsed = _read_word(path, digest, cache_dir)
                groups: dict[str, list[dict]] = {}
                for paragraph in parsed["paragraphs"]:
                    variants = [("proposed", paragraph["proposed_text"])]
                    if paragraph["changed"]:
                        variants.insert(0, ("original", paragraph["original_text"]))
                        key = paragraph["clause_ref"] or f"unmapped-paragraph-{paragraph['paragraph']}"
                        groups.setdefault(key, []).append(paragraph)
                    paragraph["evidence_ids"] = []
                    for view, text in variants:
                        if not text.strip():
                            continue
                        ev = _evidence(document.document_id, path.name,
                                       f"{paragraph['locator']}, {view}", text, "docx", digest,
                                       filename=document.filename, method="word_revision_xml")
                        output.evidence.append(ev)
                        paragraph["evidence_ids"].append(ev.id)
                for comment in parsed["comments"]:
                    output.evidence.append(_evidence(
                        document.document_id, path.name, f"comment {comment['comment_id']} ({comment['author']})",
                        comment["text"], "docx", digest, filename=document.filename,
                        method="word_comment_xml",
                    ))
                for item in parsed["issues"]:
                    output.issues.append(_issue(document.document_id,
                                                 f"{item['locator']}: {item['message']}"))
                # Bucket labels describe input purpose, independently of file format.
                # Untagged external manifests retain the existing revision detection.
                is_markup = _is_markup(document)
                if groups and is_markup:
                    authoritative_word_found = True
                for clause, paragraphs in (groups.items() if is_markup else []):
                    # Keep changed clause labels visible because cross-references may depend on them.
                    label_changed = any(
                        CLAUSE.match(p["original_text"]) and CLAUSE.match(p["proposed_text"])
                        and CLAUSE.match(p["original_text"]).group(1) != CLAUSE.match(p["proposed_text"]).group(1)
                        for p in paragraphs
                    )
                    view_text = str.strip if label_changed else without_clause_label
                    originals = "\n".join(view_text(p["original_text"]) for p in paragraphs)
                    proposals = "\n".join(view_text(p["proposed_text"]) for p in paragraphs)
                    tracker = tracker_by_clause.get(clause, [])
                    discrepancies = []
                    if not tracker:
                        if tracker_by_clause:
                            discrepancies.append("Actual DOCX amendment is absent from the transcribed tracker.")
                    elif len(tracker) == 1:
                        if _normalise(tracker[0].original_text) != _normalise(originals):
                            discrepancies.append("Tracker original wording differs from authoritative DOCX wording.")
                        if _normalise(tracker[0].proposed_text) != _normalise(proposals):
                            discrepancies.append("Tracker proposed wording differs from authoritative DOCX wording.")
                    else:
                        discrepancies.append("Multiple tracker entries refer to this clause; reconcile against the DOCX amendment.")
                    revisions = [Revision(
                        type=span["kind"], text=span["text"], revision_id=span.get("revision_id", ""),
                        author=span.get("author", ""), date=span.get("date", ""),
                    ) for p in paragraphs for span in p["spans"] if span["kind"] != "unchanged"]
                    actual_amendments.append(Amendment(
                        id=_id("a", document.document_id, digest, clause), clause_ref=clause,
                        clause_title=tracker[0].clause_title if tracker else "",
                        original_text=originals, proposed_text=proposals,
                        evidence_ids=[eid for p in paragraphs for eid in p["evidence_ids"]],
                        tracker_ids=[r.redline_id for r in tracker], revisions=revisions,
                        discrepancies=discrepancies,
                    ))
                manifest.status = "partial" if parsed["issues"] else "complete"
                manifest.detail = f"{len(groups)} amended clauses; {len(parsed['comments'])} comments"
                if not is_markup:
                    manifest.detail = "Supporting Word source; revisions retained as evidence, not current amendments. " + manifest.detail
            elif document.type in {"pdf", "pdf_scanned", "image"}:
                if document.type in {"pdf", "pdf_scanned"}:
                    if path.suffix.lower() != ".pdf" or b"%PDF-" not in path.read_bytes()[:1024]:
                        raise ValueError("Declared PDF source is not a readable PDF file")
                elif path.suffix.lower() not in SUPPORTED_IMAGES:
                    raise ValueError("Unsupported image extension")
                parsed = extract_pages(path, cache_dir, force_ocr=document.type in {"pdf_scanned", "image"})
                missing_pages = []
                for page in parsed["pages"]:
                    if not page["text"].strip():
                        missing_pages.append(page["page"])
                        output.issues.append(_issue(document.document_id,
                            f"No readable text extracted from page {page['page']}; inspect the original source."))
                        continue
                    passages = []
                    if document.type != "image":
                        # Docling supplies paragraph, list and table blocks in reading order.
                        passages = [item for item in page.get("items", []) if item["text"].strip()]
                    for passage in passages or [{"text": page["text"]}]:
                        output.evidence.append(_evidence(
                            document.document_id, path.name, f"page {page['page']}", passage["text"],
                            document.type, digest, filename=document.filename, page=page["page"],
                            method=parsed["method"], pdf_box=passage.get("bbox"),
                            section_heading=passage.get("label") in {"section_header", "title"},
                        ))
                if parsed["status"] != "success":
                    output.issues.append(_issue(document.document_id,
                        "Document extraction was incomplete; inspect the original source before relying on it."))
                manifest.status = "partial" if missing_pages or parsed["status"] != "success" else "complete"
                manifest.detail = f"{len(parsed['pages'])} pages; {parsed['engine']}"
            else:
                raise ValueError(f"Unsupported document type: {document.type}")
        except Exception as exc:
            # One failed attachment must not hide other sources or end the whole run.
            manifest.status = "failed"
            message = str(exc)[:500]
            manifest.detail = message
            output.issues.append(_issue(document.document_id, f"{document.filename}: {message}"))

    if authoritative_word_found:
        output.amendments = actual_amendments
        clauses = [amendment.clause_ref for amendment in actual_amendments]
        # Identical copies add corroborating locations, not duplicate assessments.
        unique = {}
        for amendment in actual_amendments:
            key = (amendment.clause_ref, _normalise(amendment.original_text), _normalise(amendment.proposed_text))
            if key in unique:
                prior = unique[key]
                prior.evidence_ids = list(dict.fromkeys(prior.evidence_ids + amendment.evidence_ids))
                prior.tracker_ids = list(dict.fromkeys(prior.tracker_ids + amendment.tracker_ids))
            else:
                unique[key] = amendment
        output.amendments = list(unique.values())
        for clause in set(clauses):
            versions = {(key[1], key[2]) for key in unique if key[0] == clause}
            if len(versions) > 1:
                output.issues.append(_issue("markup", f"Multiple DOCX sources conflict on clause {clause}; the current authoritative version is ambiguous."))
        for clause in tracker_by_clause.keys() - set(clauses):
            output.issues.append(_issue("tracker",
                f"Tracker reports an amendment to clause {clause}, but no such tracked amendment was found in the DOCX.", blocking=False))
    else:
        # A matter legitimately may contain no documents. Its supplied tracker is
        # the available amendment record, with its source labelled explicitly.
        for redline in matter.redlines:
            output.amendments.append(Amendment(
                id=_id("a", "tracker", redline.redline_id, redline.original_text, redline.proposed_text),
                clause_ref=redline.clause_ref, clause_title=redline.clause_title,
                original_text=redline.original_text, proposed_text=redline.proposed_text,
                evidence_ids=tracker_evidence[redline.redline_id], tracker_ids=[redline.redline_id],
            ))
        if any(d.type == "docx" and _is_markup(d) for d in matter.documents):
            output.issues.append(_issue("markup", "No usable tracked Word amendments were extracted; tracker-based amendments remain unverified."))
    if not output.amendments:
        output.issues.append(_issue("amendments", "No amendments were available for assessment."))
    return output
