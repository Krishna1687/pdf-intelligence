
import hashlib
from pathlib import Path
import re
from functools import wraps
from threading import RLock
from .paths import STORAGE
from . import cache

from .pdf_parser import extract_pdf_text
from .chunking import create_chunks
from .vector_store import store_chunks, collection


UPLOAD_DIR = STORAGE / "uploads"

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 20 * 1024 * 1024
MUTATION_LOCK = RLock()
integrity_cache = cache.BoundedCache(entries=256, bytes_limit=128 * 1024)


def serialized_mutation(function):
    @wraps(function)
    def run(*args, **kwargs):
        with MUTATION_LOCK:
            return function(*args, **kwargs)
    return run


def original_filename(name):
    return re.sub(r"^[a-f0-9]{16}_", "", name)


def registered_pdf(name):
    if not name or name != Path(name).name or "/" in name or "\\" in name or not name.lower().endswith(".pdf"):
        raise ValueError("Invalid document identifier.")
    path = UPLOAD_DIR / name
    if path.is_symlink() or path.resolve().parent != UPLOAD_DIR.resolve() or not path.is_file():
        raise FileNotFoundError("Document is unavailable. Update the selection.")
    records = collection.get(where={"document": name}, include=[], limit=1)
    if not records["ids"]:
        raise FileNotFoundError("Document is not indexed. Update the selection.")
    # Current IDs embed the original content hash. A changed file cannot be
    # paired with stale vectors, even after the response cache has expired.
    expected = re.match(r'^([a-f0-9]{16})_', name)
    if expected:
        stat = path.stat()
        key = (str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        digest = integrity_cache.get(key)
        if digest is None:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
            integrity_cache.put(key, digest)
        if digest != expected[1]:
            raise ValueError('The indexed PDF changed on disk. Restore the original file or upload the updated PDF as a new document and select it.')
    return path


def validate_documents(documents):
    # NULL explicitly means all; [] explicitly means none.
    if documents is None:
        return None
    if len(documents) > 2 or len(documents) != len(set(documents)):
        raise ValueError("Select up to two distinct documents.")
    for name in documents:
        registered_pdf(name)
    return documents


def document_signature(documents):
    # Do not answer from a partially populated index during a concurrent upload.
    if not MUTATION_LOCK.acquire(blocking=False):
        raise ValueError('The document library is being updated. Please retry after processing finishes.')
    try:
        names = documents if documents is not None else sorted({
            item['document'] for item in collection.get(include=['metadatas'])['metadatas']})
        versions = []
        for name in names:
            path = registered_pdf(name)
            stat = path.stat()
            versions.append((name, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns))
        return (str(STORAGE), cache.revision(), tuple(versions))
    finally:
        MUTATION_LOCK.release()


@serialized_mutation
def upload_document(filename, content):

    filename = Path(filename.replace("\\", "/")).name
    if len(filename) > 180 or any(ord(c) < 32 or c in '<>:"|?*' for c in filename):
        raise ValueError("Unsupported PDF filename.")

    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are allowed.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("Maximum file size is 20 MB.")

    if not content.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF file.")

    file_hash = hashlib.sha256(content).hexdigest()

    stored_name = f"{file_hash[:16]}_{filename}"
    file_path = UPLOAD_DIR / stored_name
    if file_path.is_symlink() or file_path.resolve().parent != UPLOAD_DIR.resolve():
        raise ValueError("Invalid document path.")

    # Check for duplicate content.
    for existing in UPLOAD_DIR.iterdir():
        if existing.suffix.lower() != ".pdf" or existing.is_symlink():
            continue
        if hashlib.sha256(
            existing.read_bytes()
        ).hexdigest() == file_hash:

            records = collection.get(
                where={"document": existing.name},
                include=[], limit=1
            )

            if records["ids"]:
                registered_pdf(existing.name)
                return {
                    "status": "duplicate",
                    "document": existing.name,
                    "message": "This PDF is already indexed."
                }

    file_path.write_bytes(content)
    cache.invalidate()

    try:
        pages = extract_pdf_text(file_path)
        chunks = create_chunks(pages)

        if not chunks:
            raise ValueError(
                "No readable text found in this PDF. OCR is not supported; upload a PDF with selectable text."
            )

        store_chunks(chunks)

    except Exception:
        collection.delete(
            where={"document": stored_name}
        )
        file_path.unlink(missing_ok=True)
        cache.invalidate()
        raise

    cache.invalidate()

    return {
        "status": "success",
        "document": stored_name,
        "original_filename": filename,
        "pages_with_text": len(pages),
        "chunks": len(chunks)
    }


def list_documents():

    documents = []

    for file in UPLOAD_DIR.iterdir():
        if file.suffix.lower() != ".pdf" or file.is_symlink() or not file.is_file():
            continue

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
            "original_filename": original_filename(file.name),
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


@serialized_mutation
def delete_document(filename):
    if "/" in filename or "\\" in filename:
        raise ValueError("Invalid filename.")

    if filename != Path(filename).name:
        raise ValueError("Invalid filename.")

    if not filename.lower().endswith(".pdf"):
        raise ValueError("Invalid file type.")

    file_path = UPLOAD_DIR / filename
    if file_path.is_symlink() or file_path.resolve().parent != UPLOAD_DIR.resolve():
        raise ValueError("Invalid document path.")

    if not file_path.is_file():
        raise FileNotFoundError("Document not found.")

    collection.delete(
        where={"document": filename}
    )

    file_path.unlink()
    cache.invalidate()

    return {
        "status": "success",
        "message": "Document deleted successfully.",
        "document": filename
    }
