
import requests
from conversation_api import router as conversation_router, inference_lock
from fastapi import FastAPI, HTTPException, UploadFile, File, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services.rag_engine import ask_question
from services.vector_store import collection
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from typing import Literal
from services.document_manager import registered_pdf, original_filename
from services.pdf_parser import pdf_page_count, render_pdf_page
from learning_api import router as learning_router
from quiz_api import router as quiz_router


app = FastAPI(
    title="PDF Intelligence API",
    description="Local AI-powered PDF assistant",
    version="0.5.0"
)

from services.document_manager import (
    upload_document,
    list_documents,
    delete_document,
    MAX_FILE_SIZE
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "PATCH"],
    allow_headers=["*"]
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def protect_local_writes(request, call_next):
    origin = request.headers.get("origin")
    allowed = {"http://127.0.0.1:5173", "http://localhost:5173", str(request.base_url).rstrip('/')}
    if request.method in {"POST", "PATCH", "DELETE"} and origin and origin not in allowed:
        return JSONResponse({"detail": "This local API does not accept writes from external websites."}, status_code=403)
    return await call_next(request)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: Literal['turbo', 'balanced', 'deep'] = 'balanced'
    documents: list[str] | None = Field(
        default=None,
        max_length=2
    )


@app.get("/")
def home():
    index = Path(__file__).resolve().parents[1] / "frontend" / "dist" / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {
        "application": "PDF Intelligence",
        "status": "running",
        "version": "0.5.0"
    }


@app.get("/api/health")
def health_check():
    try:
        response = requests.get(
            "http://localhost:11434/api/tags",
            timeout=5
        )
        response.raise_for_status()
        ollama_status = "connected"

    except requests.RequestException:
        ollama_status = "disconnected"

    return {
        "application": "PDF Intelligence",
        "version": "0.5.0",
        "backend": "running",
        "ollama": ollama_status,
        "indexed_chunks": collection.count()
    }


@app.post("/api/chat")
def chat(request: ChatRequest):

    question = request.question.strip()

    if not question:
        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty."
        )

    if not inference_lock.acquire(blocking=False):
        raise HTTPException(429, "Local AI is processing another request. Please wait.")
    try:
        return ask_question(question, documents=request.documents, mode=request.mode)

    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(status_code=409, detail=str(error))

    except requests.Timeout as error:
        raise HTTPException(504, "Local AI timed out. Try a narrower question.") from error

    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="Local AI service is unavailable."
        )

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to process the question."
        )
    finally:
        inference_lock.release()

@app.post("/api/documents/upload")
def upload_pdf(file: UploadFile = File(...)):

    try:
        content = file.file.read(MAX_FILE_SIZE + 1)

        return upload_document(
            file.filename or "",
            content
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except requests.RequestException as error:
        raise HTTPException(503, "Ollama is unavailable or embedding timed out. Upload was rolled back; retry after checking Ollama.") from error

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Unable to process the PDF."
        )

    finally:
        file.file.close()


@app.get("/api/documents")
def get_documents():

    return {
        "documents": list_documents()
    }


@app.delete("/api/documents/{filename}")
def remove_document(filename: str):

    try:
        return delete_document(filename)

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )
app.include_router(conversation_router)
app.include_router(learning_router)
app.include_router(quiz_router)


@app.get("/api/documents/{document_id}/file")
def view_document(document_id: str):
    try:
        path = registered_pdf(document_id)
        return FileResponse(path, media_type="application/pdf",
                            filename=original_filename(document_id), content_disposition_type="inline",
                            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error


@app.get("/api/documents/{document_id}/info")
def document_info(document_id: str):
    try:
        path = registered_pdf(document_id)
        return {"document": document_id, "original_filename": original_filename(document_id),
                "page_count": pdf_page_count(path)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error


@app.get("/api/documents/{document_id}/pages/{page_number}")
def document_page(document_id: str, page_number: int, zoom: int = Query(default=100, ge=50, le=200)):
    try:
        data = render_pdf_page(registered_pdf(document_id), page_number, zoom)
        return Response(data, media_type="image/png", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if DIST.is_dir():
    # API routes precede the build. No storage directory is exposed.
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
