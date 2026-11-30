
import chromadb
import hashlib
from .paths import STORAGE
from .embeddings import generate_embedding
from . import cache
from .performance import cache_scope, current


DB_PATH = STORAGE / "chroma"

client = chromadb.PersistentClient(
    path=str(DB_PATH),
    settings=chromadb.Settings(
        anonymized_telemetry=False
    )
)

collection = client.get_or_create_collection(
    name="pdf_intelligence",
    embedding_function=None
)


def store_chunks(chunks):
    cache.invalidate()
    for index, chunk in enumerate(chunks):
        embedding = generate_embedding(chunk["text"])

        unique_text = (
            f"{chunk['document']}:"
            f"{chunk['page']}:"
            f"{chunk['chunk_id']}:"
            f"{chunk['text']}"
        )

        chunk_id = hashlib.sha256(
            unique_text.encode("utf-8")
        ).hexdigest()

        collection.upsert(
            ids=[chunk_id],
            embeddings=[embedding],
            documents=[chunk["text"]],
            metadatas=[{
                "document": chunk["document"],
                "page": chunk["page"],
                "chunk_id": chunk["chunk_id"]
            }]
        )

        print(f"Indexed {index + 1}/{len(chunks)}")

    return collection.count()



def search_documents(question, top_k=4, documents=None):
    if documents == []:
        return None

    count = collection.count()

    if count == 0:
        return None

    key = (cache_scope.get(), tuple(documents) if documents is not None else None, count, top_k, question)
    cached = cache.retrieval.get(key)
    if cached is not None:
        if current.get():
            current.get().values['retrieval_cached'] = True
        return cached

    query_embedding = generate_embedding(
        question,
        is_query=True
    )

    # Search all documents when none are selected.
    if documents is None:
        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, count),
            include=[
                "documents",
                "metadatas",
                "distances"
            ]
        )
        cache.retrieval.put(key, result)
        return result

    # Retrieve relevant chunks from each selected PDF.
    combined = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]]
    }

    for document in dict.fromkeys(documents):

        records = collection.get(
            where={"document": document},
            include=[], limit=top_k
        )

        document_count = len(records["ids"])

        if document_count == 0:
            raise ValueError("A selected document is no longer indexed. Update the selection.")

        results = collection.query(
            query_embeddings=[query_embedding],
            where={"document": document},
            n_results=min(top_k, document_count),
            include=[
                "documents",
                "metadatas",
                "distances"
            ]
        )

        for field in combined:
            combined[field][0].extend(
                results[field][0]
            )

    cache.retrieval.put(key, combined)
    return combined

