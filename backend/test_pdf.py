
from pathlib import Path
from services.pdf_parser import extract_pdf_text

ROOT = Path(__file__).resolve().parent.parent
pdf_path = ROOT / "storage" / "uploads" / "sample.pdf"

if not pdf_path.exists():
    print("Sample PDF not found.")
    raise SystemExit(1)

pages = extract_pdf_text(pdf_path)

print("PDF extraction successful!")
print(f"Document: {pdf_path.name}")
print(f"Pages with text: {len(pages)}")

if pages:
    print("\nFirst page content:")
    print(pages[0]["text"][:1000])
else:
    print("No readable text found.")
