
import requests
from conversation_api import router as conversation_router
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from services.rag_engine import ask_question
from services.vector_store import collection


app = FastAPI(
    title="PDF Intelligence API",
    description="Local AI-powered PDF assistant",
    version="1.0.0"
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


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    documents: list[str] | None = Field(
        default=None,
        max_length=2
    )


@app.get("/")
def home():
    return {
        "application": "PDF Intelligence",
        "status": "running",
        "version": "1.0.0"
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

    try:
        return ask_question(
    question,
    documents=request.documents
)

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