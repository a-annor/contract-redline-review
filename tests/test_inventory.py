"""Tests for inventory counts, file handling and JSON output."""
import json
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
import pytest

from scripts.inventory import inspect_file, inventory, write_report

ROOT = Path(__file__).resolve().parents[1]


def test_supplied_corpus_totals_are_reproducible():
    report = inventory(ROOT / 'matters.json', ROOT)
    metrics = report['summary']
    assert metrics['matters'] == 8 and metrics['tracker_redlines'] == 48
    assert metrics['document_references'] == metrics['distinct_filenames'] == 20
    assert metrics['statuses'] == {'readable': 20}
    assert metrics['formats'] == {'docx': 7, 'pdf': 8, 'image': 5}
    assert metrics['matters_with_cover_notes'] == 8
    assert metrics['bundle_file_range'] == {'min': 0, 'max': 3}
    assert metrics['file_bytes'] == {'total': 1_198_835, 'min': 2392, 'max': 850119}
    assert metrics['pdf_pages'] == 28
    assert metrics['pdf_native_text_pages'] == 20
    assert metrics['pdf_pages_without_native_text'] == 8
    assert metrics['docx_changed_paragraphs'] == 42
    assert metrics['tracker_redlines_without_documents'] == 7
    assert all(file.get('docx_saved_pages') is None for file in report['files'] if file['format'] == 'docx')


def test_external_manifest_shared_reference_and_explicit_failures(tmp_path):
    Image.new('RGB', (37, 19)).save(tmp_path / 'unrelated-name.png')
    (tmp_path / 'corrupt.pdf').write_bytes(b'not a PDF')
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps([
        {'matter_id': 'NEW-A', 'documents': [
            {'document_id': 'picture-one', 'filename': 'unrelated-name.png', 'type': 'image'},
            {'document_id': 'missing', 'filename': 'missing.docx', 'type': 'docx'},
            {'document_id': 'bad', 'filename': 'corrupt.pdf', 'type': 'pdf'}]},
        {'matter_id': 'NEW-B', 'documents': [
            {'document_id': 'picture-two', 'filename': 'unrelated-name.png', 'type': 'image'}]},
    ]))
    report = inventory(manifest, tmp_path)
    assert report['summary']['document_references'] == 4
    assert report['summary']['distinct_filenames'] == 3
    assert report['summary']['statuses'] == {'readable': 1, 'missing': 1, 'unreadable': 1}
    image, missing, bad = report['files']
    assert image['matter_ids'] == ['NEW-A', 'NEW-B']
    assert image['document_ids'] == ['picture-one', 'picture-two']
    assert (image['image_width'], image['image_height']) == (37, 19)
    assert missing['error'] and bad['error']
    assert report['summary']['file_bytes_by_format'] == {
        'image': {'min': image['bytes'], 'max': image['bytes']},
    }
    first, second = report['bundles']
    assert first['statuses'] == {'readable': 1, 'missing': 1, 'unreadable': 1}
    assert first['known_bytes'] == image['bytes'] + bad['bytes']
    assert second['known_bytes'] == image['bytes']
    assert first['image_files'] == second['image_files'] == 1
    output = tmp_path / 'report'
    write_report(report, output)
    assert json.loads((output / 'inventory.json').read_text()) == report
    assert sorted(path.name for path in output.iterdir()) == ['inventory.json']


def test_single_record_no_files_and_path_escape_are_explicit(tmp_path):
    manifest = tmp_path / 'single.json'
    manifest.write_text(json.dumps({'matter_id': 'NEW-EMPTY', 'documents': []}))
    report = inventory(manifest, tmp_path)
    assert report['summary']['matters'] == report['summary']['matters_without_documents'] == 1
    assert report['summary']['file_bytes'] == {'total': 0, 'min': None, 'max': None}
    write_report(report, tmp_path / 'empty')
    manifest.write_text(json.dumps({'matter_id': 'NEW-ESCAPE', 'documents': [
        {'filename': '../outside.pdf', 'document_id': 'escape', 'type': 'pdf'}]}))
    assert inventory(manifest, tmp_path)['files'][0]['status'] == 'unreadable'


def test_word_revision_counts_saved_metadata_and_original_integrity(tmp_path):
    path = tmp_path / 'renamed.docx'
    ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    with ZipFile(path, 'w') as archive:
        archive.writestr('word/document.xml', f'<w:document xmlns:w="{ns}"><w:body><w:p><w:r><w:t>42.7 </w:t></w:r><w:del><w:r><w:delText>before</w:delText></w:r></w:del><w:ins><w:r><w:t>after</w:t></w:r></w:ins></w:p></w:body></w:document>')
        archive.writestr('docProps/app.xml', '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Pages>9</Pages></Properties>')
    original = path.read_bytes()
    result = inspect_file(path)
    assert result['docx_saved_pages'] == 9
    assert result['docx_insertions'] == result['docx_deletions'] == result['docx_changed_paragraphs'] == 1
    assert path.read_bytes() == original


def test_invalid_manifest_shape_is_rejected(tmp_path):
    manifest = tmp_path / 'invalid.json'
    manifest.write_text('[123]')
    with pytest.raises(ValueError, match='matter object'):
        inventory(manifest, tmp_path)
