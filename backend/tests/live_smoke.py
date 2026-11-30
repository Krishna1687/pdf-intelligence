"""Optional real Ollama smoke test using synthetic PDFs only.

Run from the repository root: .venv\Scripts\python.exe backend\tests\live_smoke.py
The fixture library can also be inspected with the launcher on a separate port.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["PDF_INTELLIGENCE_STORAGE"] = str(ROOT / ".test-storage" / "live")

import pymupdf
from fastapi.testclient import TestClient
from main import app

client = TestClient(app, base_url='http://127.0.0.1')


def upload(name, pages):
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((60, 60), text, fontsize=12)
    data = document.tobytes()
    document.close()
    response = client.post("/api/documents/upload", files={"file": (name, data, "application/pdf")})
    response.raise_for_status()
    return response.json()["document"]


resume = upload("Synthetic Resume.pdf", [
    "SYNTHETIC RESUME - Alex Example\nTECHNICAL SKILLS\nPython, SQL\nSPOKEN LANGUAGES\nEnglish, Hindi",
    "CERTIFICATIONS\nAWS Cloud Practitioner\nWORK EXPERIENCE\nNo work experience is stated in this resume."
])
course = upload("Synthetic Course.pdf", [
    "COURSE BROCHURE\nCourse topics: Python, Kubernetes.\nThis brochure describes a course, not Alex Example's experience."
])
chat = client.post("/api/conversations", json={"documents": [resume]}).json()["id"]
comparison = client.post("/api/conversations", json={"documents": [resume, course]}).json()["id"]
cases = [
    (chat, "List Alex's technical skills, spoken languages, certifications and practical work experience separately. Cite sources."),
    (chat, "Which of those technical skills are programming languages?"),
    (chat, "What is Alex's phone number? If it is not stated, say so."),
    (comparison, "Compare the course topics against the resume technical skills. Which topics are not stated in the resume? Do not treat the brochure as work experience.")
]
report = []
for identifier, question in cases:
    response = client.post(f"/api/conversations/{identifier}/chat", json={"question": question})
    item = {"question": question, "status": response.status_code, "result": response.json()}
    report.append(item)
    print(json.dumps(item, ensure_ascii=True), flush=True)
(ROOT / ".test-storage" / "live" / "smoke-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
if any(item["status"] != 200 for item in report):
    raise SystemExit(1)
