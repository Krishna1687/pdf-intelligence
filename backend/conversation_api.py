
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from services.chat_history import (
    create_conversation,
    list_conversations,
    get_messages,
    save_message,
    rename_conversation,
    delete_conversation
)

from services.rag_engine import ask_question


router = APIRouter(
    prefix="/api/conversations",
    tags=["Conversations"]
)


class ConversationCreate(BaseModel):

    title: str = Field(
        default="New conversation",
        max_length=100
    )


class ConversationRename(BaseModel):

    title: str = Field(
        min_length=1,
        max_length=100
    )


class ConversationChat(BaseModel):

    question: str = Field(
        min_length=1,
        max_length=2000
    )

    documents: list[str] | None = Field(
        default=None,
        max_length=2
    )


def verify_conversation(conversation_id):

    for conversation in list_conversations():

        if conversation["id"] == conversation_id:

            return conversation

    raise HTTPException(
        status_code=404,
        detail="Conversation not found."
    )


@router.post("")
def new_conversation(
    request: ConversationCreate
):

    title = request.title.strip()

    return create_conversation(
        title or "New conversation"
    )


@router.get("")
def conversations():

    return {
        "conversations": list_conversations()
    }


@router.get("/{conversation_id}")
def conversation_details(
    conversation_id: str
):

    conversation = verify_conversation(
        conversation_id
    )

    return {
        "conversation": conversation,
        "messages": get_messages(
            conversation_id
        )
    }


@router.patch("/{conversation_id}")
def rename_chat(
    conversation_id: str,
    request: ConversationRename
):

    verify_conversation(conversation_id)

    title = request.title.strip()

    if not title:

        raise HTTPException(
            status_code=400,
            detail="Title cannot be empty."
        )

    rename_conversation(
        conversation_id,
        title
    )

    return {
        "status": "success",
        "title": title
    }


@router.delete("/{conversation_id}")
def delete_chat(
    conversation_id: str
):

    if not delete_conversation(
        conversation_id
    ):

        raise HTTPException(
            status_code=404,
            detail="Conversation not found."
        )

    return {
        "status": "success",
        "message": "Conversation deleted."
    }


@router.post("/{conversation_id}/chat")
def conversation_chat(
    conversation_id: str,
    request: ConversationChat
):

    conversation = verify_conversation(
        conversation_id
    )

    question = request.question.strip()

    if not question:

        raise HTTPException(
            status_code=400,
            detail="Question cannot be empty."
        )

    try:

        # Load previous messages from SQLite.

        history = get_messages(
            conversation_id
        )

        # Send recent history to the RAG engine.

        result = ask_question(
            question,
            documents=request.documents,
            history=history[-4:]
        )

        # Save the new question.

        save_message(
            conversation_id,
            "user",
            question
        )

        # Save the generated answer and sources.

        save_message(
            conversation_id,
            "assistant",
            result["answer"],
            result["sources"]
        )

        if conversation["title"] == "New conversation":

            rename_conversation(
                conversation_id,
                question[:60]
            )

        return {
            "conversation_id": conversation_id,
            "answer": result["answer"],
            "sources": result["sources"]
        }

    except Exception as error:

        print(
            f"Conversation processing failed: {error}"
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to process conversation."
        )
