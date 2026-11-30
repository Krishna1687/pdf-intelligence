
import requests

OLLAMA_URL = "http://localhost:11434/api/embed"
EMBEDDING_MODEL = "nomic-embed-text"


def generate_embedding(text, is_query=False):
    prefix = "search_query: " if is_query else "search_document: "

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": EMBEDDING_MODEL,
            "input": prefix + text
        },
        timeout=120
    )

    response.raise_for_status()

    return response.json()["embeddings"][0]
