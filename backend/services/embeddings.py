
import requests
from time import perf_counter
from . import cache
from .performance import current, cache_scope

OLLAMA_URL = "http://localhost:11434/api/embed"
EMBEDDING_MODEL = "nomic-embed-text"


def generate_embedding(text, is_query=False):
    metrics = current.get()
    started = perf_counter()
    key = (EMBEDDING_MODEL, cache_scope.get(), text)
    if is_query:
        cached = cache.embeddings.get(key)
        if cached is not None:
            if metrics:
                metrics.values['embedding_cached'] = True
                metrics.values['embedding_ms'] += (perf_counter() - started) * 1000
            return cached
    prefix = "search_query: " if is_query else "search_document: "

    response = requests.post(
        OLLAMA_URL,
        json={
            "model": EMBEDDING_MODEL,
            "keep_alive": "5m",
            "input": prefix + text
        },
        timeout=(5, 60)
    )

    response.raise_for_status()

    data = response.json()
    if metrics:
        metrics.values['ai_requests'] += 1
        metrics.values['embedding_requests'] += 1
        metrics.values['embedding_ms'] += (perf_counter() - started) * 1000
        metrics.ollama(data, 'embedding', perf_counter() - started)
    result = data['embeddings'][0]
    if is_query:
        cache.embeddings.put(key, result)
    return result
