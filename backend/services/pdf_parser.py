
import pymupdf
from pathlib import Path
from threading import Lock

PDF_LOCK = Lock()


def extract_pdf_text(file_path):
    pages = []

    with PDF_LOCK:
        try:
            # Opening malformed files by path can retain a Windows handle in
            # the native exception traceback, preventing transactional cleanup.
            document = pymupdf.open(stream=Path(file_path).read_bytes(), filetype='pdf')
        except pymupdf.FileDataError as error:
            raise ValueError('Invalid or damaged PDF. Export a readable PDF and retry.') from error
        with document:
            if document.needs_pass:
                raise ValueError('Password-protected PDFs are unsupported. Upload an unlocked copy.')
            for page_number, page in enumerate(document, start=1):
                text = page.get_text().strip()

                if text:
                    pages.append({
                        "document": Path(file_path).name,
                        "page": page_number,
                        "text": text
                    })

    return pages


def pdf_page_count(file_path):
    with PDF_LOCK, pymupdf.open(file_path) as document:
        return len(document)


def render_pdf_page(file_path, page_number, zoom=100):
    # One bounded raster at a time; no whole-PDF rasterization or extra assets.
    with PDF_LOCK, pymupdf.open(file_path) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError("PDF page is out of range.")
        page = document[page_number - 1]
        width, height = page.rect.width, page.rect.height
        if width <= 0 or height <= 0:
            raise ValueError("This PDF page has invalid dimensions.")
        scale = min(zoom / 100, 2400 / max(width, height), (4_000_000 / (width * height)) ** 0.5)
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False).tobytes("png")
