from threading import Lock
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from services.chat_history import (
    create_conversation, list_conversations, get_conversation, get_messages,
    rename_conversation, delete_conversation, set_documents, save_exchange,
)
from services.document_manager import validate_documents
from services.rag_engine import ask_question

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])
# Single inference at a time keeps local model memory and CPU usage bounded.
inference_lock = Lock()


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=100)
    documents: list[str] | None = Field(default=None, max_length=2)


class ConversationUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    documents: list[str] | None = Field(default=None, max_length=2)


class ConversationChat(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    documents: list[str] | None = Field(default=None, max_length=2)


def verify_conversation(conversation_id):
    conversation = get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(404, "Conversation not found.")
    return conversation


def checked_selection(documents):
    try:
        return validate_documents(documents)
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(409, str(error)) from error


@router.post("")
def new_conversation(request: ConversationCreate):
    documents = checked_selection(request.documents)
    conversation = create_conversation(request.title.strip() or "New conversation")
    if documents is not None:
        conversation = set_documents(conversation["id"], documents)
    return conversation


@router.get("")
def conversations():
    return {"conversations": list_conversations()}


@router.get("/{conversation_id}")
def conversation_details(conversation_id: str):
    return {"conversation": verify_conversation(conversation_id),
            "messages": get_messages(conversation_id)}


@router.patch("/{conversation_id}")
def update_chat(conversation_id: str, request: ConversationUpdate):
    verify_conversation(conversation_id)
    if request.title is not None and not request.title.strip():
        raise HTTPException(400, "Title cannot be empty.")
    if "documents" in request.model_fields_set:
        checked_selection(request.documents)
        set_documents(conversation_id, request.documents)
    if request.title is not None:
        rename_conversation(conversation_id, request.title)
    return {"status": "success", "conversation": verify_conversation(conversation_id)}


@router.delete("/{conversation_id}")
def delete_chat(conversation_id: str):
    if not delete_conversation(conversation_id):
        raise HTTPException(404, "Conversation not found.")
    return {"status": "success", "message": "Conversation deleted."}


@router.post("/{conversation_id}/chat")
def conversation_chat(conversation_id: str, request: ConversationChat):
    question = request.question.strip()
    if not question:
        raise HTTPException(400, "Question cannot be empty.")
    if not inference_lock.acquire(blocking=False):
        raise HTTPException(429, "Local AI is processing another request. Please wait.")
    try:
        conversation = verify_conversation(conversation_id)
        # Compatibility with older clients; omitted scope always uses SQLite.
        if "documents" in request.model_fields_set and request.documents != conversation["documents"]:
            checked_selection(request.documents)
            conversation = set_documents(conversation_id, request.documents)
        documents = checked_selection(conversation["documents"])
        history = get_messages(conversation_id, limit=4, scope_version=conversation["scope_version"])
        result = ask_question(question, documents=documents, history=history)
        checked_selection(documents)
        save_exchange(conversation_id, question, result, conversation["scope_version"])
        return {"conversation_id": conversation_id, **result}
    except HTTPException:
        raise
    except requests.Timeout as error:
        raise HTTPException(504, "Local AI timed out. Try a narrower question.") from error
    except requests.RequestException as error:
        raise HTTPException(503, "Ollama is unavailable. Start Ollama and check the required models.") from error
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    except Exception as error:
        raise HTTPException(500, "Unable to process this conversation. No messages were saved.") from error
    finally:
        inference_lock.release()
