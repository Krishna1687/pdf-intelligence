
import sqlite3
import json

from .paths import STORAGE
from contextlib import contextmanager
from uuid import uuid4
from datetime import datetime, timezone


DB_PATH = STORAGE / "chat_history.db"

DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_database():

    with get_connection() as connection:

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                sources TEXT DEFAULT '[]',
                created_at TEXT NOT NULL,

                FOREIGN KEY (conversation_id)
                REFERENCES conversations(id)
                ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_chat
            ON messages(conversation_id, id);
        """)
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(conversations)")}
        if "documents" not in columns:
            connection.execute("ALTER TABLE conversations ADD COLUMN documents TEXT DEFAULT NULL")
        if "scope_version" not in columns:
            connection.execute("ALTER TABLE conversations ADD COLUMN scope_version INTEGER NOT NULL DEFAULT 0")
        message_columns = {row["name"] for row in connection.execute("PRAGMA table_info(messages)")}
        if "scope_version" not in message_columns:
            connection.execute("ALTER TABLE messages ADD COLUMN scope_version INTEGER NOT NULL DEFAULT 0")
        if "performance" not in message_columns:
            connection.execute("ALTER TABLE messages ADD COLUMN performance TEXT DEFAULT NULL")


def decode_conversation(row):
    if row is None:
        return None
    result = dict(row)
    result["documents"] = json.loads(result["documents"]) if result["documents"] is not None else None
    return result


def get_conversation(conversation_id):
    with get_connection() as connection:
        return decode_conversation(connection.execute(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone())


def set_documents(conversation_id, documents):
    encoded = json.dumps(documents) if documents is not None else None
    with get_connection() as connection:
        connection.execute(
            "UPDATE conversations SET documents = ?, scope_version = scope_version + 1, updated_at = ? WHERE id = ? AND documents IS NOT ?",
            (encoded, timestamp(), conversation_id, encoded)
        )
    return get_conversation(conversation_id)


def save_exchange(conversation_id, question, result, scope_version):
    """Commit both messages and the initial title, or neither."""
    now = timestamp()
    with get_connection() as connection:
        row = connection.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if row is None or row["scope_version"] != scope_version:
            raise ValueError("Conversation selection changed. Please retry your question.")
        connection.executemany(
            "INSERT INTO messages (conversation_id, role, content, sources, created_at, scope_version, performance) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(conversation_id, "user", question, "[]", now, scope_version, None),
             (conversation_id, "assistant", result["answer"], json.dumps(result["sources"]), now, scope_version, json.dumps(result.get('performance')))]
        )
        title = " ".join(question.split())[:60] if row["title"] == "New conversation" else row["title"]
        connection.execute("UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?", (title, now, conversation_id))


def create_conversation(title="New conversation"):

    conversation_id = str(uuid4())
    now = timestamp()

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO conversations
            (id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
        """, (conversation_id, title, now, now))

    return get_conversation(conversation_id)


def list_conversations():

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT * FROM conversations
            ORDER BY updated_at DESC
        """).fetchall()

    return [decode_conversation(row) for row in rows]


def save_message(
    conversation_id,
    role,
    content,
    sources=None
):

    if role not in ("user", "assistant"):
        raise ValueError("Invalid message role.")

    now = timestamp()

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO messages
            (
                conversation_id,
                role,
                content,
                sources,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            conversation_id,
            role,
            content,
            json.dumps(sources or []),
            now
        ))

        connection.execute("""
            UPDATE conversations
            SET updated_at = ?
            WHERE id = ?
        """, (now, conversation_id))


def get_messages(conversation_id, limit=None, scope_version=None):

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT * FROM messages
            WHERE conversation_id = ? AND (? IS NULL OR scope_version = ?)
            ORDER BY id DESC LIMIT ?
        """, (conversation_id, scope_version, scope_version, limit if limit is not None else -1)).fetchall()[::-1]

    messages = []

    for row in rows:
        message = dict(row)
        message["sources"] = json.loads(
            message["sources"]
        )
        message['performance'] = json.loads(message['performance']) if message['performance'] else None
        messages.append(message)

    return messages


def rename_conversation(conversation_id, title):

    title = title.strip()

    if not title:
        raise ValueError("Title cannot be empty.")

    with get_connection() as connection:

        result = connection.execute("""
            UPDATE conversations
            SET title = ?, updated_at = ?
            WHERE id = ?
        """, (
            title,
            timestamp(),
            conversation_id
        ))

        return result.rowcount > 0


def delete_conversation(conversation_id):

    with get_connection() as connection:

        result = connection.execute("""
            DELETE FROM conversations
            WHERE id = ?
        """, (conversation_id,))

        return result.rowcount > 0


initialize_database()
