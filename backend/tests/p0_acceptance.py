"""Real-model synthetic acceptance; no production documents or databases.

Run with the project Python. Each invocation creates a fresh isolated library.
Assertions check explicit expectations, not general semantic entailment.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
FOLDER = ROOT / '.test-storage' / ('p0-acceptance-' + uuid4().hex[:8])
os.environ['PDF_INTELLIGENCE_STORAGE'] = str(FOLDER)

import pymupdf
from fastapi.testclient import TestClient
from main import app
from services import rag_engine as rag, vector_store as vectors
from services.pdf_parser import extract_pdf_text
from services.document_manager import registered_pdf

client = TestClient(app, base_url='http://127.0.0.1')
report = {'storage': str(FOLDER), 'ingestion': [], 'queries': [], 'checks': []}


def save():
    (FOLDER / 'acceptance.json').write_text(json.dumps(report, indent=2), encoding='utf-8')


def check(name, condition):
    report['checks'].append({'name': name, 'passed': bool(condition)})
    save()
    print(json.dumps(report['checks'][-1]), flush=True)


def pdf(pages):
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            remaining = page.insert_textbox(pymupdf.Rect(45, 45, 550, 790), text, fontsize=11)
            assert remaining >= 0, 'Fixture text overflow'
        return doc.tobytes()


def upload(name, content):
    started = time.perf_counter()
    response = client.post('/api/documents/upload', files={'file': (name, content, 'application/pdf')})
    record = {'name': name, 'seconds': time.perf_counter() - started,
              'status': response.status_code, 'result': response.json()}
    report['ingestion'].append(record)
    print(json.dumps(record), flush=True)
    return response


resume = pdf(['SYNTHETIC RESUME\nCONTACT INFORMATION\nMira Example\nmira@example.invalid\nTECHNICAL SKILLS\nPython, SQL, Docker\nSPOKEN LANGUAGES\nEnglish, Hindi',
              'CERTIFICATIONS\nCloud Foundations Certificate\nEDUCATION\nBSc Computer Science, 2023\nPROFESSIONAL EXPERIENCE\nEngineer at Example Labs, 2023-2025\nBuilt an inventory API using Python and SQL.\nPROJECTS\nWarehouse stock tracking service.'])
technical = pdf(['SYNTHETIC TECHNICAL REPORT\nPROJECT OVERVIEW\nProject Cedar is a local telemetry pipeline.\nARCHITECTURE\nThe collector uses Rust. The durable queue uses SQLite.\nPERFORMANCE TARGET\nThe target ingestion rate is 240 events per second.',
                 'BENCHMARK RESULTS\nScenario                 Events per second\nNormal load              180\nPeak load                225\nTEST CONDITIONS\nAll measurements used one local worker and a 512 MB memory budget.',
                 'RELIABILITY\nThe queue retains events for 72 hours.\nOPERATIONS\nThe restart recovery objective is 45 seconds.\nLIMITATIONS\nNetwork replication is outside the project scope.'])
memo = pdf(['SYNTHETIC OPERATIONS MEMO\nProject Birch has a retention period of 14 days.\nThe project owner is Noor Example.\nThe approved deployment region is Pune.'])
long_pdf = pdf([f'SYNTHETIC LONG REPORT - SECTION {number}\n'
                f'Section {number} records the audit marker CEDAR-{number:03d}.\n'
                'The local archive preserves signed event summaries for operational review.\n' * 3
                for number in range(1, 41)])
course = pdf(['SYNTHETIC COURSE BROCHURE\nCOURSE TOPICS\nPython, Kubernetes\nDURATION\n12 weeks'])

documents = {}
for name, content in [('Acceptance Resume.pdf', resume), ('Technical Report.pdf', technical),
                      ('Operations Memo.pdf', memo), ('Long Report.pdf', long_pdf), ('Course.pdf', course)]:
    result = upload(name, content)
    check('ingestion ' + name, result.status_code == 200)
    documents[name] = result.json()['document']
    pages = extract_pdf_text(registered_pdf(documents[name]))
    check('page provenance ' + name, all(page['document'] == documents[name] for page in pages))

# Real simultaneous requests, including duplicate content, with an API liveness check.
with ThreadPoolExecutor(max_workers=3) as pool:
    futures = [pool.submit(upload, 'Concurrent Memo.pdf', pdf(['Concurrent upload marker ALPHA'])),
               pool.submit(upload, 'Concurrent Course.pdf', pdf(['COURSE TOPICS\nRust, SQLite']))]
    health_started = time.perf_counter()
    health = client.get('/api/health')
    report['health_during_upload_ms'] = (time.perf_counter() - health_started) * 1000
    concurrent = [future.result() for future in futures]
check('simultaneous ingestion and health', all(result.status_code == 200 for result in concurrent) and health.status_code == 200)

for name, expected_pages in [('Acceptance Resume.pdf', 2), ('Technical Report.pdf', 3), ('Long Report.pdf', 40)]:
    doc = documents[name]
    info = client.get(f'/api/documents/{doc}/info').json()
    page = client.get(f'/api/documents/{doc}/pages/{expected_pages}')
    check('viewer ' + name, info['page_count'] == expected_pages and page.content.startswith(b'\x89PNG'))
    (FOLDER / (name.replace('.pdf', '') + '.png')).write_bytes(page.content)

# An image-only PDF must be rejected cleanly: OCR is not implemented.
with pymupdf.open(stream=memo, filetype='pdf') as original:
    image = original[0].get_pixmap().tobytes('png')
with pymupdf.open() as scanned:
    page = scanned.new_page()
    page.insert_image(page.rect, stream=image)
    scan = scanned.tobytes()
check('scanned PDF rejected without OCR', upload('Scan.pdf', scan).status_code == 400)
check('damaged PDF rejected', upload('Damaged.pdf', b'%PDF-1.7\nbroken').status_code == 400)


def ask(label, question, names, expected=(), forbidden=(), history=None, no_generation=False):
    selection = [documents[name] for name in names]
    start = time.perf_counter()
    result = rag.ask_question(question, documents=selection, history=history, cache_namespace='p0-acceptance')
    report['queries'].append({'case': label, 'question': question, 'seconds': time.perf_counter() - start, 'result': result})
    answer = result['answer'].casefold()
    check(label, all(word.casefold() in answer for word in expected)
          and not any(word.casefold() in answer for word in forbidden)
          and all(source['document'] in selection for source in result['sources'])
          and (not no_generation or result['performance']['generation_requests'] == 0))
    print(json.dumps(report['queries'][-1]), flush=True)
    return result


ask('skills first', 'List technical skills', ['Acceptance Resume.pdf'], ['Python', 'SQL', 'Docker'], ['Hindi'], no_generation=True)
ask('skills cached', 'List technical skills', ['Acceptance Resume.pdf'], ['Python'], no_generation=True)
ask('multi-section', 'List skills, certifications and professional experience separately', ['Acceptance Resume.pdf'], ['Python', 'Certificate', 'inventory API'], no_generation=True)
ask('contact field', 'What is the email address?', ['Acceptance Resume.pdf'], ['mira@example.invalid'], no_generation=True)
ask('direct factual', 'What is the target ingestion rate for Project Cedar?', ['Technical Report.pdf'], ['240'])
ask('table factual', 'What events per second were measured under peak load?', ['Technical Report.pdf'], ['225'])
ask('multi-section reasoning', 'What database holds the durable queue and how long are events retained?', ['Technical Report.pdf'], ['SQLite', '72'])
ask('scope switch', 'What is the retention period?', ['Operations Memo.pdf'], ['14'], ['72'])
ask('scope return', 'What is the retention period?', ['Technical Report.pdf'], ['72'], ['14 days'])
ask('document-specific', 'What technical skills are listed in the resume only?', ['Acceptance Resume.pdf', 'Course.pdf'], ['Python', 'SQL', 'Docker'], ['Kubernetes'], no_generation=True)
ask('context followup', 'How long does it retain events?', ['Technical Report.pdf'], ['72'], history=[{'role':'user','content':'What is the durable queue in Project Cedar?'}, {'role':'assistant','content':'The durable queue uses SQLite. [Source 1]'}])
missing = ask('absent answer', "What is Mira's salary?", ['Acceptance Resume.pdf'])
check('absent answer abstains', any(term in missing['answer'].lower() for term in ['insufficient', 'could not establish', 'not provided', 'not stated', 'not mention']))
long_doc = documents['Long Report.pdf']
start = time.perf_counter()
retrieved = vectors.search_documents('audit marker CEDAR-040', documents=[long_doc], top_k=4)
report['long_retrieval_ms'] = (time.perf_counter() - start) * 1000
report['long_retrieval_pages'] = [item['page'] for item in retrieved['metadatas'][0]]
check('long retrieval finds requested final page', 40 in report['long_retrieval_pages'])
check('long document indexed through final page', any(item['page'] == 40 for item in vectors.collection.get(where={'document':long_doc}, include=['metadatas'])['metadatas']))
check('long retrieval scope', all(item['document'] == long_doc for item in retrieved['metadatas'][0]))

# Only delete the synthetic concurrent document; the original library is retained.
deleted = concurrent[0].json()['document']
vectors.search_documents('ALPHA', documents=[deleted])
response = client.delete('/api/documents/' + deleted)
check('delete removes searchable content', response.status_code == 200 and not vectors.collection.get(where={'document':deleted}, include=[])['ids'])
try:
    rag.ask_question('List skills', documents=[deleted])
    check('deleted selection refuses stale cache', False)
except FileNotFoundError:
    check('deleted selection refuses stale cache', True)

report['documents'] = documents
save()
print('REPORT ' + str(FOLDER / 'acceptance.json'), flush=True)
raise SystemExit(0 if all(item['passed'] for item in report['checks']) else 1)
