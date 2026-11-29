#!/usr/bin/env python3
"""Measure manifest-referenced sources without OCR, inference or source modification."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import pypdfium2
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.extractors.word import W, parse_docx

IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.tif', '.tiff', '.bmp'}


def inspect_file(path: Path) -> dict:
    """Read file characteristics; native text availability is not OCR accuracy."""
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        with pypdfium2.PdfDocument(path) as document:
            native_pages = 0
            for page in document:
                text = page.get_textpage()
                try:
                    native_pages += bool(text.get_text_range().strip())
                finally:
                    text.close()
                    page.close()
            return {'format': 'pdf', 'pdf_pages': len(document),
                    'pdf_native_text_pages': native_pages,
                    'pdf_pages_without_native_text': len(document) - native_pages}
    if suffix in IMAGE_EXTENSIONS:
        with Image.open(path) as image:
            width, height = image.size
            image.verify()
        return {'format': 'image', 'image_width': width, 'image_height': height}
    if suffix == '.docx':
        parsed = parse_docx(path)
        with ZipFile(path) as archive:
            body = ET.fromstring(archive.read('word/document.xml'))
            saved_pages = None
            if 'docProps/app.xml' in archive.namelist():
                properties = ET.fromstring(archive.read('docProps/app.xml'))
                pages = properties.find('{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages')
                if pages is not None and (pages.text or '').isdigit():
                    saved_pages = int(pages.text)
        changed = [paragraph for paragraph in parsed['paragraphs'] if paragraph['changed']]
        return {'format': 'docx', 'docx_saved_pages': saved_pages,
                'docx_insertions': len(list(body.iter(W + 'ins'))),
                'docx_deletions': len(list(body.iter(W + 'del'))),
                'docx_changed_paragraphs': len(changed),
                'docx_changed_clauses': len({p['clause_ref'] for p in changed if p['clause_ref']}),
                'docx_unmapped_changed_paragraphs': sum(not p['clause_ref'] for p in changed),
                'issues': [issue['message'] for issue in parsed['issues']]}
    raise ValueError(f'Unsupported source extension: {suffix or "none"}')


def value_range(values: list[int]) -> dict:
    return {'min': min(values) if values else None, 'max': max(values) if values else None}


def inventory(manifest: Path, input_root: Path) -> dict:
    raw = json.loads(manifest.read_text())
    matters = raw if isinstance(raw, list) else [raw]
    if not all(isinstance(matter, dict) for matter in matters):
        raise ValueError('The manifest must be one matter object or an array of matter objects.')
    root = input_root.resolve()
    sources = {}
    reference_count = 0
    for matter in matters:
        for document in matter.get('documents', []):
            filename = document['filename']
            entry = sources.setdefault(filename, {'filename': filename, 'matter_ids': [],
                'document_ids': [], 'declared_types': [], 'status': 'pending'})
            reference_count += 1
            for key, value in [('matter_ids', matter.get('matter_id', '')),
                               ('document_ids', document.get('document_id', '')),
                               ('declared_types', document.get('type', ''))]:
                if value not in entry[key]:
                    entry[key].append(value)
    for entry in sources.values():
        try:
            filename = Path(entry['filename'])
            if filename.is_absolute() or '..' in filename.parts:
                raise ValueError('Source filename must be relative to the input root.')
            path = (root / filename).resolve()
            if not path.is_relative_to(root):
                raise ValueError('Source path escapes the input root.')
            if not path.is_file():
                entry.update(status='missing', error='Referenced file is missing.')
                continue
            entry['bytes'] = path.stat().st_size
            entry.update(inspect_file(path), status='readable')
        except Exception as exc:
            entry.update(status='unreadable', error=f'{type(exc).__name__}: {exc}')
    files = list(sources.values())
    readable = [file for file in files if file['status'] == 'readable']
    sizes = [file['bytes'] for file in files if 'bytes' in file]
    pdfs = [file for file in readable if file['format'] == 'pdf']
    images = [file for file in readable if file['format'] == 'image']
    words = [file for file in readable if file['format'] == 'docx']
    return {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'manifest': manifest.name,
        'method': 'Full manifest census; native PDF text only, no OCR or model calls. Word counts describe main-document XML, not rendered pages or legal findings.',
        'summary': {
            'matters': len(matters), 'tracker_redlines': sum(len(m.get('redlines', [])) for m in matters),
            'matters_without_documents': sum(not m.get('documents') for m in matters),
            'tracker_redlines_without_documents': sum(len(m.get('redlines', [])) for m in matters if not m.get('documents')),
            'document_references': reference_count, 'distinct_filenames': len(files),
            'statuses': dict(Counter(file['status'] for file in files)),
            'formats': dict(Counter(file['format'] for file in readable)),
            'declared_types': dict(Counter(kind for file in files for kind in file['declared_types'])),
            'file_bytes': {'total': sum(sizes), **value_range(sizes)},
            'pdf_pages': sum(file['pdf_pages'] for file in pdfs),
            'pdf_page_range': value_range([file['pdf_pages'] for file in pdfs]),
            'pdf_native_text_pages': sum(file['pdf_native_text_pages'] for file in pdfs),
            'pdf_pages_without_native_text': sum(file['pdf_pages_without_native_text'] for file in pdfs),
            'image_width_range': value_range([file['image_width'] for file in images]),
            'image_height_range': value_range([file['image_height'] for file in images]),
            'docx_changed_paragraphs': sum(file['docx_changed_paragraphs'] for file in words),
            'docx_changed_clauses_per_file': sum(file['docx_changed_clauses'] for file in words),
            'docx_insertions': sum(file['docx_insertions'] for file in words),
            'docx_deletions': sum(file['docx_deletions'] for file in words),
        },
        'files': files,
    }


def write_reports(report: dict, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / 'inventory.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    fields = list(dict.fromkeys(key for file in report['files'] for key in file)) or ['filename', 'status']
    with (output_dir / 'inventory.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for file in report['files']:
            writer.writerow({key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                             for key, value in file.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path('matters.json'))
    parser.add_argument('--input-root', type=Path, default=Path('.'))
    parser.add_argument('--output-dir', type=Path, default=Path('var/inventory'))
    args = parser.parse_args()
    report = inventory(args.manifest, args.input_root)
    write_reports(report, args.output_dir)
    print(f"Inspected {report['summary']['distinct_filenames']} referenced filenames; reports: {args.output_dir}")
    return int(any(file['status'] != 'readable' for file in report['files']))


if __name__ == '__main__':
    raise SystemExit(main())
