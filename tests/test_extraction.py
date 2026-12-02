"""Extraction tests exercise source content, not dataset-specific runtime rules."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend.app.skills.document_intelligence import extract_matter, resolve_source
from backend.app.extractors.word import parse_docx
from backend.app.models import DocumentInput, MatterInput

ROOT = Path(__file__).resolve().parents[1]
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def matter(index=0):
    return MatterInput.model_validate(json.loads((ROOT / "matters.json").read_text())[index])


def make_word(path, body, comments=None):
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", f'<w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
        if comments:
            archive.writestr("word/comments.xml", f'<w:comments xmlns:w="{W}">{comments}</w:comments>')


def test_word_reconstructs_both_views_and_revision_metadata(tmp_path):
    path = tmp_path / "negotiation.docx"
    make_word(path, '''<w:p><w:r><w:t>42.7</w:t><w:tab/><w:t>Pay within </w:t></w:r>
        <w:del w:id="10" w:author="Counsel" w:date="2026-11-01T10:00:00Z"><w:r><w:delText>30</w:delText></w:r></w:del>
        <w:ins w:id="11" w:author="Counsel"><w:r><w:t>60</w:t></w:r></w:ins>
        <w:r><w:t> days.</w:t></w:r></w:p>''')
    before = path.read_bytes()
    paragraph = parse_docx(path)["paragraphs"][0]
    assert paragraph["clause_ref"] == "42.7"
    assert paragraph["original_text"] == "42.7\tPay within 30 days."
    assert paragraph["proposed_text"] == "42.7\tPay within 60 days."
    deleted = next(s for s in paragraph["spans"] if s["kind"] == "deleted")
    assert deleted["author"] == "Counsel"
    assert deleted["revision_id"] == "10"
    assert path.read_bytes() == before


def test_comments_and_unsupported_revisions_are_exposed(tmp_path):
    path = tmp_path / "comments.docx"
    make_word(path, '''<w:p><w:pPr><w:pPrChange w:id="4"/></w:pPr>
       <w:commentRangeStart w:id="8"/><w:r><w:t>3.1 A clause.</w:t></w:r>
       <w:commentRangeEnd w:id="8"/><w:r><w:commentReference w:id="8"/></w:r></w:p>''',
       '<w:comment w:id="8" w:author="Reader"><w:p><w:r><w:t>Check the exception.</w:t></w:r></w:p></w:comment>')
    parsed = parse_docx(path)
    assert parsed["comments"][0]["text"] == "Check the exception."
    assert parsed["paragraphs"][0]["comments"][0]["author"] == "Reader"
    assert parsed["issues"][0]["code"] == "unsupported_revision"


@pytest.mark.parametrize("index,expected", [(1, 6), (2, 5), (3, 5), (4, 8), (5, 3), (6, 10), (7, 5)])
def test_actual_docx_amendments_are_captured(index, expected, tmp_path):
    input_matter = matter(index)
    input_matter.documents = [d for d in input_matter.documents if d.type == "docx"]
    result = extract_matter(input_matter, ROOT, tmp_path)
    assert len(result.amendments) == expected
    assert not [i for i in result.issues if i.blocking]
    assert all(a.original_text != a.proposed_text for a in result.amendments)
    assert all(a.revisions and a.evidence_ids for a in result.amendments)
    assert all(e.source_hash for e in result.evidence)


def test_tracker_discrepancy_and_unlisted_change_are_preserved(tmp_path):
    input_matter = matter(6)
    input_matter.documents = [d for d in input_matter.documents if d.type == "docx"]
    result = extract_matter(input_matter, ROOT, tmp_path)
    unlisted = [a for a in result.amendments if not a.tracker_ids]
    assert any(a.clause_ref == "8.1" for a in unlisted)
    assert all(a.discrepancies for a in unlisted)
    assert "undisputed" in next(a.proposed_text for a in result.amendments if a.clause_ref == "8.1")


def test_no_document_matter_uses_labelled_tracker(tmp_path):
    result = extract_matter(matter(), ROOT, tmp_path)
    assert len(result.amendments) == 7
    assert result.documents == []
    assert not result.issues
    assert all(a.tracker_ids and not a.revisions for a in result.amendments)
    evidence = {e.id: e for e in result.evidence}
    assert all(evidence[e].kind == "tracker" for a in result.amendments for e in a.evidence_ids)


def test_renaming_identifiers_files_and_merchant_does_not_change_extracted_terms(tmp_path):
    original = matter(1)
    doc = next(d for d in original.documents if d.type == "docx")
    copied = tmp_path / "different-name.docx"
    copied.write_bytes((ROOT / doc.filename).read_bytes())
    renamed = original.model_copy(deep=True)
    renamed.matter_id = "NEW-123"
    renamed.merchant["legal_name"] = "A different merchant"
    renamed.documents = [DocumentInput(document_id="CUSTOM-SOURCE", filename=copied.name, type="docx")]
    original.documents = [doc]
    a = extract_matter(original, ROOT, tmp_path / "cache-a")
    b = extract_matter(renamed, tmp_path, tmp_path / "cache-b")
    assert [(x.clause_ref, x.original_text, x.proposed_text) for x in a.amendments] == [
        (x.clause_ref, x.original_text, x.proposed_text) for x in b.amendments]


def test_word_extraction_is_cached_by_content(tmp_path, monkeypatch):
    import backend.app.skills.document_intelligence as extraction
    input_matter = matter(1)
    input_matter.documents = [d for d in input_matter.documents if d.type == "docx"]
    first = extract_matter(input_matter, ROOT, tmp_path)
    monkeypatch.setattr(extraction, "parse_docx", lambda _path: pytest.fail("cache was not reused"))
    second = extract_matter(input_matter, ROOT, tmp_path)
    assert first.model_dump() == second.model_dump()


def test_missing_and_unsafe_sources_are_blocking_without_losing_tracker(tmp_path):
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id="bad", filename="../outside.docx", type="docx")]
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert result.documents[0].status == "failed"
    assert any(i.blocking and i.source_id == "bad" for i in result.issues)
    assert len(result.amendments) == 7
    with pytest.raises(ValueError, match="relative"):
        resolve_source(tmp_path, "/etc/passwd")


def test_failed_attachment_does_not_hide_other_sources(tmp_path, monkeypatch):
    import backend.app.skills.document_intelligence as extraction
    (tmp_path / "image.png").write_bytes(b"not-an-image")
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id="image", filename="image.png", type="image")]
    monkeypatch.setattr(extraction, "extract_pages", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("OCR unavailable")))
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert any(e.kind == "metadata" for e in result.evidence)
    assert any(e.kind == "context" for e in result.evidence)
    assert any("OCR unavailable" in i.message for i in result.issues)


def test_pdf_image_adapter_retains_pages_and_ocr_method(tmp_path, monkeypatch):
    import backend.app.skills.document_intelligence as extraction
    (tmp_path / "image.png").write_bytes(b"image")
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id="image", filename="image.png", type="image")]
    def fake_pages(path, cache_dir, *, force_ocr):
        assert force_ocr is True
        return {"status": "success", "engine": "Docling test adapter", "method": "docling_ocr",
                "pages": [{"page": 1, "text": "Annual volume EUR 250,000,000."}]}
    monkeypatch.setattr(extraction, "extract_pages", fake_pages)
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    source = next(e for e in result.evidence if e.source_id == "image")
    assert source.page == 1 and source.filename == "image.png"
    assert source.extraction_method == "docling_ocr"
    assert result.documents[0].status == "complete"


@pytest.mark.parametrize("kind", ["pdf", "pdf_scanned"])
def test_pdf_blocks_are_individual_passages_with_page_citations(tmp_path, monkeypatch, kind):
    import backend.app.skills.document_intelligence as extraction
    (tmp_path / "terms.pdf").write_bytes(b"%PDF-terms")
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id="terms", filename="terms.pdf", type=kind)]
    texts = ["The reserve period is 180 days.", "| Volume | EUR 250,000,000 |"]

    def fake_pages(path, cache_dir, *, force_ocr):
        assert force_ocr == (kind == "pdf_scanned")
        return {"status": "success", "engine": "Docling test adapter", "method": "docling_ocr",
                "pages": [{"page": 4, "text": "\n".join(texts),
                           "items": [{"text": texts[0], "label": "text",
                                      "bbox": {"l": 50, "t": 600, "r": 400, "b": 575, "coord_origin": "BOTTOMLEFT"}},
                                     {"text": texts[1], "label": "table"}]}]}

    monkeypatch.setattr(extraction, "extract_pages", fake_pages)
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    passages = [item for item in result.evidence if item.source_id == "terms"]
    assert [item.text for item in passages] == texts
    assert [item.locator for item in passages] == ["page 4", "page 4"]
    assert all(item.page == 4 and item.filename == "terms.pdf" for item in passages)
    assert passages[0].bbox == [50, 600, 400, 575] and passages[0].bbox_origin == "BOTTOMLEFT"
    assert passages[1].bbox is None
    assert len({item.id for item in passages}) == 2


@pytest.mark.parametrize("purpose", [{"role": "supporting"}, {"bucket": "supporting"}, {"bucket": "other"}])
def test_supporting_word_revisions_do_not_replace_current_tracker(tmp_path, purpose):
    make_word(tmp_path / "historical.docx", '''<w:p><w:r><w:t>42.1 Prior </w:t></w:r>
      <w:del><w:r><w:delText>old</w:delText></w:r></w:del>
      <w:ins><w:r><w:t>new</w:t></w:r></w:ins></w:p>''')
    input_matter = matter()
    supporting = DocumentInput(document_id="prior", filename="historical.docx", type="docx")
    input_matter.documents = [supporting.model_copy(update=purpose)]
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert len(result.amendments) == 7
    assert not any(a.clause_ref == "42.1" for a in result.amendments)
    assert any(e.source_id == "prior" and "new" in e.text for e in result.evidence)
    assert not any(i.blocking for i in result.issues)


def test_conflicting_markup_versions_block_but_identical_copies_do_not(tmp_path):
    markup = '''<w:p><w:r><w:t>42.1 Prior </w:t></w:r>
      <w:del><w:r><w:delText>old</w:delText></w:r></w:del>
      <w:ins><w:r><w:t>new</w:t></w:r></w:ins></w:p>'''
    make_word(tmp_path / "a.docx", markup)
    make_word(tmp_path / "b.docx", markup)
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id=n, filename=n+".docx", type="docx") for n in ["a", "b"]]
    identical = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert len(identical.amendments) == 1
    assert not any(i.blocking for i in identical.issues)
    make_word(tmp_path / "b.docx", markup.replace("<w:t>new</w:t>", "<w:t>different</w:t>"))
    conflicting = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert len(conflicting.amendments) == 2
    assert any(i.blocking and "conflict" in i.message for i in conflicting.issues)


def test_docling_picture_placeholder_is_not_source_evidence(tmp_path, monkeypatch):
    """Regression: Docling's image-not-available markup is a renderer message."""
    from types import SimpleNamespace
    from backend.app.extractors import docling_reader as reader
    monkeypatch.setenv("HF_HOME", str(tmp_path / "models"))
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    path = tmp_path / "source.pdf"
    path.write_bytes(b"%PDF-source")
    prov = [SimpleNamespace(page_no=1, bbox=None)]
    picture = SimpleNamespace(label=SimpleNamespace(value="picture"), prov=prov,
                              export_to_markdown=lambda **kwargs: "<!-- Image not available -->")
    table = SimpleNamespace(label=SimpleNamespace(value="table"), prov=prov,
                            export_to_markdown=lambda **kwargs: "| Committed volume | EUR 850,000,000 |")
    document = SimpleNamespace(iterate_items=lambda: iter([(picture, 0), (table, 0)]), pages={1: None})
    converter = SimpleNamespace(convert=lambda *args, **kwargs: SimpleNamespace(
        status=SimpleNamespace(value="success"), document=document))
    monkeypatch.setattr(reader, "_converter", lambda force: converter)
    monkeypatch.setattr(reader.importlib.metadata, "version", lambda _name: "test")
    result = reader.extract_pages(path, tmp_path / "cache")
    assert "Image not available" not in result["pages"][0]["text"]
    assert "850,000,000" in result["pages"][0]["text"]


def test_changed_clause_number_is_not_normalised_away(tmp_path):
    make_word(tmp_path / "numbering.docx", '''<w:p>
       <w:del><w:r><w:delText>42.1</w:delText></w:r></w:del>
       <w:ins><w:r><w:t>42.2</w:t></w:r></w:ins>
       <w:r><w:tab/><w:t>Same wording.</w:t></w:r></w:p>''')
    input_matter = matter()
    input_matter.documents = [DocumentInput(document_id="markup", filename="numbering.docx", type="docx")]
    result = extract_matter(input_matter, tmp_path, tmp_path / "cache")
    assert result.amendments[0].original_text.startswith("42.1")
    assert result.amendments[0].proposed_text.startswith("42.2")


def test_metadata_citations_keep_field_locations_and_manifest_source(tmp_path):
    input_matter = matter()
    input_matter.documents = []
    input_matter.metadata_source = 'external-pack.json: Imported matter'
    result = extract_matter(input_matter, tmp_path, tmp_path / 'cache')
    evidence = next(e for e in result.evidence if e.locator == 'merchant.legal_name')
    assert evidence.source_name == input_matter.metadata_source
    assert evidence.text == input_matter.merchant['legal_name']
    assert evidence.kind == 'metadata'
    assert not any(e.locator == 'metadata_source' for e in result.evidence)
