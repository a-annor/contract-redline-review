"""Render a frozen PDF page and locate its cited passages on the rendered image."""
from contextlib import closing
from io import BytesIO
from math import isfinite
from pathlib import Path


class PdfPageUnavailable(Exception):
    pass


def _relative_box(passage: dict, width: float, height: float) -> list[float] | None:
    bounds, origin = passage.get('bbox'), passage.get('bbox_origin')
    if not bounds or len(bounds) != 4 or origin not in {'TOPLEFT', 'BOTTOMLEFT'}:
        return None
    if not all(isfinite(value) for value in bounds):
        return None
    left, top, right, bottom = bounds
    if origin == 'BOTTOMLEFT':
        top, bottom = height - top, height - bottom
    # Docling's page coordinates are relative to the displayed page.
    box = [max(0, min(1, value)) for value in (left / width, top / height, right / width, bottom / height)]
    return box if box[0] < box[2] and box[1] < box[3] else None


def render_pdf_page(path: Path, page_number: int, passages: list[dict]) -> tuple[bytes, int, list[list[float]]]:
    import pypdfium2
    from docling.utils.locks import pypdfium2_lock

    try:
        with pypdfium2_lock, pypdfium2.PdfDocument(path) as pdf:
            total = len(pdf)
            if not 1 <= page_number <= total:
                raise IndexError(page_number)
            with closing(pdf[page_number - 1]) as page:
                width, height = page.get_size()
                if not all(isfinite(size) and size > 0 for size in (width, height)):
                    raise ValueError('Invalid page dimensions')
                # Cap the raster size even when a PDF advertises an oversized page.
                with closing(page.render(scale=min(2, 1800 / max(width, height)))) as bitmap:
                    output = BytesIO()
                    bitmap.to_pil().save(output, format='PNG')
                boxes = [box for passage in passages if (box := _relative_box(passage, width, height))]
    except (pypdfium2.PdfiumError, ValueError, OverflowError, OSError) as exc:
        raise PdfPageUnavailable from exc
    return output.getvalue(), total, boxes
