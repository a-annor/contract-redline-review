"""Read Word revision XML without accepting changes or modifying the source.

Word's ordinary paragraph API can omit deleted text. We instead walk the OOXML
in document order, constructing the original and proposed views independently.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
CLAUSE = re.compile(r"^\s*(\d+(?:\.\d+)+(?:\([A-Za-z0-9]+\))?)(?:[\s.:]|$)")
UNSUPPORTED = {
    "moveFrom", "moveTo", "moveFromRangeStart", "moveToRangeStart",
    "rPrChange", "pPrChange", "tblPrChange", "trPrChange", "tcPrChange",
    "cellIns", "cellDel", "cellMerge", "numberingChange", "sectPrChange",
    "customXmlInsRangeStart", "customXmlDelRangeStart",
}
MAX_PACKAGE_BYTES = 50 * 1024 * 1024


def _read_xml(archive: ZipFile, name: str) -> ET.Element:
    data = archive.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("XML document type/entity declarations are not supported")
    return ET.fromstring(data)


def _spans(node: ET.Element, kind: str = "unchanged", revision: dict | None = None) -> list[dict]:
    """Retain exact text and revision attribution; never concatenate both views."""
    tag = node.tag.removeprefix(W)
    if tag in {"ins", "del", "moveFrom", "moveTo"}:
        kind = {"ins": "inserted", "del": "deleted", "moveFrom": "deleted", "moveTo": "inserted"}[tag]
        revision = {
            "revision_id": node.get(W + "id", ""),
            "author": node.get(W + "author", ""),
            "date": node.get(W + "date", ""),
        }
    if tag in {"t", "delText"}:
        return [{"kind": kind, "text": node.text or "", **(revision or {})}]
    if tag == "tab":
        return [{"kind": kind, "text": "\t", **(revision or {})}]
    if tag in {"br", "cr"}:
        return [{"kind": kind, "text": "\n", **(revision or {})}]
    if tag == "noBreakHyphen":
        return [{"kind": kind, "text": "\u2011", **(revision or {})}]
    return [span for child in node for span in _spans(child, kind, revision)]


def parse_docx(path: Path) -> dict:
    """Return paragraphs, exact revision spans, comments and unsupported features.

    Clause labels are read from document content, not filenames or matter IDs.
    Paragraph positions remain useful locators even when a clause cannot be mapped.
    """
    try:
        with ZipFile(path) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_PACKAGE_BYTES:
                raise ValueError("DOCX package exceeds the extraction size limit")
            root = _read_xml(archive, "word/document.xml")
            body = root.find(W + "body")
            if body is None:
                raise ValueError("DOCX has no document body")
            comments = {}
            if "word/comments.xml" in archive.namelist():
                for item in _read_xml(archive, "word/comments.xml").iter(W + "comment"):
                    comments[item.get(W + "id", "")] = {
                        "comment_id": item.get(W + "id", ""),
                        "author": item.get(W + "author", ""),
                        "date": item.get(W + "date", ""),
                        "text": "".join(x.text or "" for x in item.iter(W + "t")),
                    }
            paragraphs, issues = [], []
            structural = [item for item in body.iter()
                          if item.tag in {W + "ins", W + "del"}
                          and not any(child.tag in {W + "t", W + "delText"} for child in item.iter())]
            if structural:
                issues.append({"locator": "document body", "code": "unsupported_revision",
                               "message": "Tracked paragraph/row/cell structure changes require original-file review"})
            last_clause = ""
            for index, paragraph in enumerate(body.iter(W + "p"), start=1):
                spans = _spans(paragraph)
                original = "".join(s["text"] for s in spans if s["kind"] != "inserted")
                proposed = "".join(s["text"] for s in spans if s["kind"] != "deleted")
                match = CLAUSE.match(original) or CLAUSE.match(proposed)
                if match:
                    last_clause = match.group(1)
                clause_ref = match.group(1) if match else last_clause
                # Keep full text, including labels, for faithful evidence display.
                comment_ids = {
                    item.get(W + "id") for item in paragraph.iter()
                    if item.tag in {W + "commentRangeStart", W + "commentReference"}
                }
                unsupported = sorted({
                    item.tag.removeprefix(W) for item in paragraph.iter()
                    if item.tag.removeprefix(W) in UNSUPPORTED
                })
                if unsupported:
                    issues.append({
                        "locator": f"paragraph {index}",
                        "message": "Unsupported revision structures require original-file review: " + ", ".join(unsupported),
                        "code": "unsupported_revision",
                    })
                changed = original != proposed
                if changed and not clause_ref:
                    issues.append({"locator": f"paragraph {index}", "message": "Changed paragraph has no identifiable clause label", "code": "unmapped_revision"})
                if original.strip() or proposed.strip() or comment_ids:
                    paragraphs.append({
                        "paragraph": index,
                        "clause_ref": clause_ref,
                        "original_text": original,
                        "proposed_text": proposed,
                        "spans": spans,
                        "changed": changed,
                        "locator": f"clause {clause_ref}, paragraph {index}" if clause_ref else f"paragraph {index}",
                        "comments": [comments[c] for c in sorted(comment_ids) if c in comments],
                    })
            # Headers, footnotes and other parts are not silently treated as body text.
            for name in archive.namelist():
                if name.startswith("word/") and name.endswith(".xml") and name not in {"word/document.xml", "word/comments.xml"}:
                    if name.startswith(("word/header", "word/footer", "word/footnotes", "word/endnotes")):
                        part = _read_xml(archive, name)
                        if any(x.tag in {W + "ins", W + "del"} for x in part.iter()):
                            issues.append({"locator": name, "message": "Tracked changes outside the document body require original-file review", "code": "unsupported_revision"})
            return {"paragraphs": paragraphs, "comments": list(comments.values()), "issues": issues}
    except (BadZipFile, KeyError, ET.ParseError) as exc:
        raise ValueError(f"Cannot read Word document: {exc}") from exc


def without_clause_label(text: str) -> str:
    match = CLAUSE.match(text)
    return text[match.end():].strip() if match else text.strip()
