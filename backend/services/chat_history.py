
import sqlite3
import json

from pathlib import Path
from contextlib import contextmanager
from uuid import uuid4
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "storage" / "chat_history.db"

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


def create_conversation(title="New conversation"):

    conversation_id = str(uuid4())
    now = timestamp()

    with get_connection() as connection:

        connection.execute("""
            INSERT INTO conversations
            (id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
        """, (conversation_id, title, now, now))

    return {
        "id": conversation_id,
        "title": title,
        "created_at": now,
        "updated_at": now
    }


def list_conversations():

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT * FROM conversations
            ORDER BY updated_at DESC
        """).fetchall()

    return [dict(row) for row in rows]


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


def get_messages(conversation_id):

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
        """, (conversation_id,)).fetchall()

    messages = []

    for row in rows:
        message = dict(row)
        message["sources"] = json.loads(
            message["sources"]
        )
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
