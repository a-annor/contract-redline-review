"""Validate and store the markup and supporting files for a new review."""
from pathlib import Path
from shutil import copyfileobj, rmtree
from uuid import uuid4
from zipfile import ZipFile

import pypdfium2
from fastapi import HTTPException, Request
from PIL import Image
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .extractors.word import parse_docx
from .models import DocumentInput
from .skills.document_intelligence import UPLOADED_SOURCE_PREFIX


MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
FORM_OVERHEAD = 64 * 1024
IMAGE_FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG'}


class UploadTooLarge(MultiPartException):
    pass


async def read_upload_form(request: Request, *, require_markup: bool) -> FormData:
    # The custom header requires a cross-origin browser request to preflight.
    if request.headers.get('x-verity-upload') != '1':
        raise HTTPException(403, 'Submit files from the upload documents page.')
    if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'multipart/form-data':
        raise HTTPException(415, 'Submit documents as a multipart form.')

    async def bounded_body():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES + FORM_OVERHEAD:
                raise UploadTooLarge('Upload size limit exceeded')
            yield chunk

    try:
        return await MultiPartParser(request.headers, bounded_body(), max_files=MAX_FILES + int(require_markup),
                                     max_fields=3, max_part_size=1024).parse()
    except UploadTooLarge:
        raise HTTPException(413, 'Choose files totalling 30 MB or less.') from None
    except MultiPartException:
        raise HTTPException(400, 'Choose up to five supporting files and try again.') from None


def validate_document(path: Path, *, is_markup: bool) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix == '.pdf':
            from docling.utils.locks import pypdfium2_lock

            with path.open('rb') as file:
                if not file.read(8).startswith(b'%PDF-'):
                    raise ValueError('Invalid PDF header')
            # Share Docling's lock because PDFium is used on the review thread too.
            with pypdfium2_lock, pypdfium2.PdfDocument(path) as pdf:
                if not 1 <= len(pdf) <= 100:
                    raise HTTPException(422, 'Each PDF must contain between 1 and 100 pages.')
            return 'pdf'
        if suffix == '.docx':
            with ZipFile(path) as archive:
                if any(name.lower().endswith('/vbaproject.bin') for name in archive.namelist()):
                    raise HTTPException(415, 'Choose a Word document without macros.')
            parsed = parse_docx(path)
            if is_markup and not any(paragraph['changed'] for paragraph in parsed['paragraphs']):
                raise HTTPException(422, 'Choose a Word document with tracked text changes.')
            return 'docx'
        with Image.open(path) as image:
            if image.format != IMAGE_FORMATS[suffix]:
                raise ValueError('Image format differs from extension')
            if image.width * image.height > 20_000_000 or getattr(image, 'is_animated', False):
                raise HTTPException(422, 'Choose a still image of 20 megapixels or less.')
            image.load()
        return 'image'
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, f'“{path.name}” could not be read as a {suffix[1:].upper()} file.') from None


def save_uploads(root: Path, files: list[UploadFile], *, markup: UploadFile | None) -> list[DocumentInput]:
    if len(files) > MAX_FILES:
        raise HTTPException(422, 'Choose up to five supporting files.')
    uploads = [(file, False) for file in files]
    if markup is not None:
        uploads.insert(0, (markup, True))
    if any(not file.size or file.size > MAX_FILE_BYTES for file, _ in uploads):
        raise HTTPException(413, 'Each file must contain data and be 10 MB or less.')
    if sum(file.size for file, _ in uploads) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'Choose files totalling 30 MB or less.')

    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.mkdir(mode=0o700)
    try:
        documents = []
        for file, is_markup in uploads:
            name = file.filename or ''
            if (not name or len(name.encode()) > 180 or '/' in name or '\\' in name
                    or any(ord(char) < 32 or ord(char) == 127 for char in name)):
                raise HTTPException(422, 'Rename the file using a short filename, then try again.')
            suffix = Path(name).suffix.lower()
            if is_markup and suffix != '.docx':
                raise HTTPException(415, 'Choose a tracked-changes Word (.docx) file for the current markup.')
            if suffix not in {'.pdf', '.docx', *IMAGE_FORMATS}:
                raise HTTPException(415, 'Choose PDF, DOCX, PNG or JPEG files.')
            source_id = uuid4().hex
            path = root / source_id / name
            path.parent.mkdir(mode=0o700)
            with path.open('xb') as target:
                copyfileobj(file.file, target)
            documents.append(DocumentInput(
                document_id=source_id, filename=f'{UPLOADED_SOURCE_PREFIX}/{source_id}/{name}',
                type=validate_document(path, is_markup=is_markup),
                role='markup' if is_markup else 'supporting',
                bucket='redlines' if is_markup else 'supporting',
            ))
        return documents
    except Exception:
        rmtree(root)
        raise
