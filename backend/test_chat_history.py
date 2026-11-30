
from services.chat_history import (
    create_conversation,
    save_message,
    list_conversations,
    get_messages,
    rename_conversation,
    delete_conversation
)


chat = create_conversation("Database test")
chat_id = chat["id"]

try:
    save_message(
        chat_id,
        "user",
        "What is RAG?"
    )

    save_message(
        chat_id,
        "assistant",
        "RAG stands for Retrieval-Augmented Generation."
    )

    messages = get_messages(chat_id)

    assert len(messages) == 2
    assert messages[0]["role"] == "user"

    print("\nSaved messages:")

    for message in messages:
        print(
            message["role"],
            ":",
            message["content"]
        )

    assert rename_conversation(
        chat_id,
        "RAG learning session"
    )

    assert any(
        chat["id"] == chat_id
        and chat["title"] == "RAG learning session"
        for chat in list_conversations()
    )

    print("\nConversation rename successful!")

finally:
    assert delete_conversation(chat_id)

assert get_messages(chat_id) == []

print("Conversation deletion successful!")
print("All chat history tests passed!")
