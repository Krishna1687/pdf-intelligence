from threading import Lock, Thread, RLock, Event
import asyncio
import json
from queue import Queue, Empty, Full
from time import perf_counter
from typing import Literal
from uuid import UUID, uuid4
import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from services.chat_history import (
    create_conversation, list_conversations, get_conversation, get_messages,
    rename_conversation, delete_conversation, set_documents, save_exchange,
)
from services.document_manager import validate_documents
from services.rag_engine import ask_question
from services.performance import Cancellation, Cancelled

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
    mode: Literal['turbo', 'balanced', 'deep'] = 'balanced'
    request_id: UUID = Field(default_factory=uuid4)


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
        result = ask_question(question, documents=documents, history=history, mode=request.mode,
                              cache_namespace=(conversation_id, conversation['scope_version']))
        checked_selection(documents)
        save_exchange(conversation_id, question, result, conversation["scope_version"])
        return {"conversation_id": conversation_id, **result}
    except HTTPException:
        raise
    except requests.Timeout as error:
        raise HTTPException(504, "Local AI timed out. Try a narrower question.") from error
    except requests.RequestException as error:
        raise HTTPException(503, "Ollama is unavailable. Start Ollama and check the required models.") from error
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(409, str(error)) from error
    except Exception as error:
        raise HTTPException(500, "Unable to process this conversation. No messages were saved.") from error
    finally:
        inference_lock.release()

# Only one worker is permitted by inference_lock. State is local and bounded.
active_requests = {}
active_requests_lock = RLock()


@router.post('/{conversation_id}/requests/{request_id}/cancel')
async def cancel_chat(conversation_id: str, request_id: UUID):
    with active_requests_lock:
        entry = active_requests.get(str(request_id))
    if entry is None or entry[0] != conversation_id:
        raise HTTPException(404, 'This request is no longer active. Reopen the chat to check completion.')
    stopped = await asyncio.to_thread(entry[1].cancel)
    return {'status':'stopping' if stopped else 'already_completed'}


@router.post('/{conversation_id}/chat/stream')
async def stream_chat(conversation_id: str, payload: ConversationChat, request: Request):
    question = payload.question.strip()
    if not question:
        raise HTTPException(400, 'Question cannot be empty.')
    if not inference_lock.acquire(blocking=False):
        raise HTTPException(429, 'Local AI is processing another request. Please wait.')
    try:
        conversation = verify_conversation(conversation_id)
        if 'documents' in payload.model_fields_set and payload.documents != conversation['documents']:
            checked_selection(payload.documents)
            conversation = set_documents(conversation_id, payload.documents)
        documents = checked_selection(conversation['documents'])
        history = get_messages(conversation_id, limit=4, scope_version=conversation['scope_version'])
        identifier = str(payload.request_id)
        cancellation = Cancellation(180 if payload.mode != 'deep' else 240)
        with active_requests_lock:
            if identifier in active_requests:
                raise HTTPException(409, 'Request identifier is already active.')
            active_requests[identifier] = (conversation_id, cancellation)
    except Exception:
        inference_lock.release()
        raise
    events = Queue(maxsize=128)
    completed = Event()
    started = perf_counter()

    def send(event):
        while True:
            cancellation.check()
            try:
                events.put(event, timeout=0.1)
                return
            except Full:
                continue

    def worker():
        def error_event(detail):
            if cancellation.event.is_set():
                return
            while True:
                try:
                    events.put_nowait({'type':'error', 'detail':detail})
                    return
                except Full:
                    try: events.get_nowait()
                    except Empty: pass
        try:
            result = ask_question(question, documents=documents, history=history, mode=payload.mode,
                                  on_event=send, cancel=cancellation,
                                  cache_namespace=(conversation_id, conversation['scope_version']))
            checked_selection(documents)
            with cancellation.lock:
                cancellation.check()
                if result.get('performance'):
                    result['performance']['total_ms'] = round((perf_counter() - started) * 1000, 3)
                save_exchange(conversation_id, question, result, conversation['scope_version'])
                cancellation.finalized = True
            send({'type':'stage','stage':'Complete'})
            send({'type':'final','conversation_id':conversation_id, **result})
        except Cancelled:
            pass
        except (requests.Timeout, TimeoutError):
            error_event('Local AI timed out. Try Turbo mode or a narrower question. No new messages were saved.')
        except requests.RequestException:
            error_event('Ollama disconnected or ended generation early. No new messages were saved.')
        except (ValueError, FileNotFoundError, HTTPException) as error:
            error_event(error.detail if isinstance(error, HTTPException) else str(error))
        except Exception:
            error_event('Unable to complete the response. No new messages were saved.')
        finally:
            completed.set()
            with active_requests_lock:
                active_requests.pop(identifier, None)
            inference_lock.release()

    Thread(target=worker, daemon=True, name='pdf-inference').start()

    async def body():
        try:
            yield json.dumps({'type':'started','request_id':identifier}) + '\n'
            while not completed.is_set() or not events.empty():
                if await request.is_disconnected():
                    await asyncio.to_thread(cancellation.cancel)
                    break
                try:
                    event = await asyncio.to_thread(events.get, True, 0.25)
                    yield json.dumps(event, ensure_ascii=False) + '\n'
                except Empty:
                    # Heartbeat carries no fake progress and keeps idle streams observable.
                    yield json.dumps({'type':'heartbeat'}) + '\n'
        finally:
            if not cancellation.finalized:
                await asyncio.to_thread(cancellation.cancel)

    return StreamingResponse(body(), media_type='application/x-ndjson',
                             headers={'Cache-Control':'no-store', 'X-Accel-Buffering':'no'})
