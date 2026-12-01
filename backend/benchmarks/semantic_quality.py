"""Real local-model quality probe on a separate synthetic multi-section report."""
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
folder = ROOT / '.test-storage/semantic-quality'
os.environ['PDF_INTELLIGENCE_STORAGE'] = str(folder)
sys.path.insert(0, str(ROOT / 'backend'))
import pymupdf
from services.document_manager import upload_document
from services.semantic_learning import generate_semantic

with pymupdf.open() as pdf:
    for text in ['CONTROL\nA controller is defined as a device that monitors pressure.\nThe controller uses a pressure sensor.\nIf pressure exceeds 80 kPa, the controller opens the relief valve.',
                 'RECOVERY\nIf pressure falls below 60 kPa, the controller closes the relief valve.\nThe sensor sends measurements to the controller.\nSAMPLING\nThe sampling interval is 2 seconds.']:
        pdf.new_page().insert_text((50,50), text)
    doc = upload_document('Pressure Control Technical Report.pdf', pdf.tobytes())['document']
result = generate_semantic([doc], kind='explain', concept='controller')
folder.mkdir(parents=True,exist_ok=True)
(folder/'quality.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({key:result[key] for key in ['answer','elapsed_ms','validation_fallback_groups','grounded_claims','performance']}),flush=True)
