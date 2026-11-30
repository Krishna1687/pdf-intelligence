
from pathlib import Path
from services.pdf_parser import extract_pdf_text
from services.chunking import create_chunks
from services.vector_store import (
    store_chunks,
    search_documents
)


ROOT = Path(__file__).resolve().parent.parent
pdf_path = ROOT / "storage" / "uploads" / "sample.pdf"

if not pdf_path.exists():
    print("Sample PDF not found.")
    raise SystemExit(1)

print("Reading PDF...")
pages = extract_pdf_text(pdf_path)

print("Creating chunks...")
chunks = create_chunks(pages)

if not chunks:
    print("No readable content found.")
    raise SystemExit(1)

print(f"Total chunks: {len(chunks)}")

print("\nGenerating and storing embeddings...")
total = store_chunks(chunks)

print(f"\nTotal stored vectors: {total}")
print("Vector indexing successful!")

while True:
    question = input("\nSearch your PDF: ").strip()

    if question.lower() == "exit":
        break

    if not question:
        continue

    results = search_documents(question)

    if not results:
        print("No documents found.")
        continue

    for index, text in enumerate(
        results["documents"][0]
    ):
        metadata = results["metadatas"][0][index]
        distance = results["distances"][0][index]

        print("\n------------------------")
        print(f"Result: {index + 1}")
        print(f"Document: {metadata['document']}")
        print(f"Page: {metadata['page']}")
        print(f"Distance: {distance:.4f}")
        print(f"\n{text}")
