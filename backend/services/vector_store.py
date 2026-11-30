
import chromadb
import hashlib
from pathlib import Path
from .embeddings import generate_embedding


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "storage" / "chroma"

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

    count = collection.count()

    if count == 0:
        return None

    query_embedding = generate_embedding(
        question,
        is_query=True
    )

    # Search all documents when none are selected.
    if not documents:
        return collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, count),
            include=[
                "documents",
                "metadatas",
                "distances"
            ]
        )

    # Retrieve relevant chunks from each selected PDF.
    combined = {
        "documents": [[]],
        "metadatas": [[]],
        "distances": [[]]
    }

    for document in dict.fromkeys(documents):

        records = collection.get(
            where={"document": document},
            include=[]
        )

        document_count = len(records["ids"])

        if document_count == 0:
            continue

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

        for key in combined:
            combined[key][0].extend(
                results[key][0]
            )

    return combined

