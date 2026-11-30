
import pymupdf
from pathlib import Path


def extract_pdf_text(file_path):
    pages = []

    with pymupdf.open(file_path) as document:
        for page_number, page in enumerate(document, start=1):
            text = page.get_text().strip()

            if text:
                pages.append({
                    "document": Path(file_path).name,
                    "page": page_number,
                    "text": text
                })

    return pages
