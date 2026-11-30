
from pathlib import Path
from services.pdf_parser import extract_pdf_text
from services.chunking import create_chunks


ROOT = Path(__file__).resolve().parent.parent
pdf_path = ROOT / "storage" / "uploads" / "sample.pdf"

if not pdf_path.exists():
    print("Sample PDF not found.")
    raise SystemExit(1)

pages = extract_pdf_text(pdf_path)
chunks = create_chunks(pages)

print("\nPDF INTELLIGENCE - CHUNKING TEST")
print("--------------------------------")
print(f"Document: {pdf_path.name}")
print(f"Pages with text: {len(pages)}")
print(f"Total chunks: {len(chunks)}")

for chunk in chunks[:3]:
    print("\n--------------------------------")
    print(f"Page: {chunk['page']}")
    print(f"Chunk ID: {chunk['chunk_id']}")
    print(f"Characters: {len(chunk['text'])}")
    print("\nContent:")
    print(chunk["text"])

if chunks:
    print("\nChunking completed successfully!")
else:
    print("\nNo chunks generated.")
