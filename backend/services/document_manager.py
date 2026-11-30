
import hashlib
from pathlib import Path

from .pdf_parser import extract_pdf_text
from .chunking import create_chunks
from .vector_store import store_chunks, collection


ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = ROOT / "storage" / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 20 * 1024 * 1024


def upload_document(filename, content):

    filename = Path(filename).name

    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are allowed.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("Maximum file size is 20 MB.")

    if not content.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file.")

    file_hash = hashlib.sha256(content).hexdigest()

    stored_name = f"{file_hash[:16]}_{filename}"
    file_path = UPLOAD_DIR / stored_name

    # Check for duplicate content.
    for existing in UPLOAD_DIR.glob("*.pdf"):
        if hashlib.sha256(
            existing.read_bytes()
        ).hexdigest() == file_hash:

            records = collection.get(
                where={"document": existing.name},
                include=["metadatas"]
            )

            if records["ids"]:
                return {
                    "status": "duplicate",
                    "document": existing.name,
                    "message": "This PDF is already indexed."
                }

    file_path.write_bytes(content)

    try:
        pages = extract_pdf_text(file_path)
        chunks = create_chunks(pages)

        if not chunks:
            raise ValueError(
                "No readable text found in this PDF."
            )

        store_chunks(chunks)

    except Exception:
        collection.delete(
            where={"document": stored_name}
        )
        file_path.unlink(missing_ok=True)
        raise

    return {
        "status": "success",
        "document": stored_name,
        "original_filename": filename,
        "pages_with_text": len(pages),
        "chunks": len(chunks)
    }


def list_documents():

    documents = []

    for file in UPLOAD_DIR.glob("*.pdf"):

        records = collection.get(
            where={"document": file.name},
            include=["metadatas"]
        )

        pages = {
            item["page"]
            for item in records["metadatas"]
        }

        documents.append({
            "document": file.name,
            "size_bytes": file.stat().st_size,
            "pages_with_text": len(pages),
            "chunks": len(records["ids"]),
            "status": (
                "indexed"
                if records["ids"]
                else "not_indexed"
            )
        })

    return documents


def delete_document(filename):

    if filename != Path(filename).name:
        raise ValueError("Invalid filename.")

    if not filename.lower().endswith(".pdf"):
        raise ValueError("Invalid file type.")

    file_path = UPLOAD_DIR / filename

    if not file_path.is_file():
        raise FileNotFoundError("Document not found.")

    collection.delete(
        where={"document": filename}
    )

    file_path.unlink()

    return {
        "status": "success",
        "message": "Document deleted successfully.",
        "document": filename
    }
