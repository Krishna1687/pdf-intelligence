"""Comparable, synthetic-only RAG benchmark; never uses production storage."""
import argparse
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['PDF_INTELLIGENCE_STORAGE'] = str(ROOT / '.test-storage' / 'turbo-benchmark')
import pymupdf
import requests
from services import rag_engine as rag
from services import vector_store as vectors
from services.document_manager import upload_document

parser = argparse.ArgumentParser()
parser.add_argument('--label', default='before')
parser.add_argument('--cold', action='store_true')
parser.add_argument('--quick', action='store_true')
parser.add_argument('--warm-only', action='store_true')
args = parser.parse_args()
folder = Path(os.environ['PDF_INTELLIGENCE_STORAGE'])
manifest = folder / 'fixtures.json'
if manifest.exists():
    docs = json.loads(manifest.read_text())
else:
    def upload(name, text):
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(40, 40, 550, 800), text, fontsize=11)
        data = doc.tobytes()
        doc.close()
        return upload_document(name, data)['document']
    docs = {
        'resume': upload('Benchmark Resume.pdf', 'SYNTHETIC RESUME\nCONTACT INFORMATION\nAlex Example\nalex@example.invalid\nTECHNICAL SKILLS\nPython, SQL, Docker, Git\nSPOKEN LANGUAGES\nEnglish, Hindi\nCERTIFICATIONS\nCloud Foundations Certificate\nEDUCATION\nBSc Computer Science, Example University, 2020-2023\nPROFESSIONAL EXPERIENCE\nJunior Developer, Example Labs, 2023-2025\nBuilt an internal inventory API using Python and SQL.\nPROJECTS\nInventory service: tracked stock levels and generated weekly reports.\n' + 'The inventory service records stock changes and validates item identifiers. ' * 8),
        'course': upload('Benchmark Course.pdf', 'SYNTHETIC COURSE BROCHURE\nCOURSE MODULES\nPython fundamentals\nSQL queries\nKubernetes deployment\nCOURSE TOPICS\nPython, SQL, Kubernetes\nCERTIFICATION\nA completion certificate is offered.\nDURATION\n12 weeks\n')
    }
    manifest.write_text(json.dumps(docs))

http_post = requests.post
raw_search = rag.search_documents
raw_rewrite = rag.rewrite_question
embedding = vectors.generate_embedding
records = []
active = {}

def timed_post(url, *a, **kw):
    started = time.perf_counter()
    response = http_post(url, *a, **kw)
    duration = time.perf_counter() - started
    if not kw.get('json', {}).get('stream'):
        data = response.json()
        active.setdefault('ollama', []).append({'endpoint': url.rsplit('/', 1)[-1], 'seconds': duration,
            'model': kw.get('json', {}).get('model'),
            **{key: data.get(key) for key in ('total_duration','load_duration','prompt_eval_count','prompt_eval_duration','eval_count','eval_duration')}})
    return response

def timed_search(*a, **kw):
    started = time.perf_counter()
    try: return raw_search(*a, **kw)
    finally: active['retrieval_seconds_including_embedding'] = time.perf_counter() - started

def timed_rewrite(*a, **kw):
    started = time.perf_counter()
    try: return raw_rewrite(*a, **kw)
    finally: active['rewrite_seconds'] = time.perf_counter() - started

def timed_embedding(*a, **kw):
    started = time.perf_counter()
    try: return embedding(*a, **kw)
    finally: active['embedding_seconds'] = time.perf_counter() - started

question = 'So what are the main applicable skills in the document?'
cases = [('skills_cold' if args.cold else 'skills_first', question, [docs['resume']], None),
         ('skills_warm', question, [docs['resume']], None),
         ('factual', 'What did Alex build at Example Labs?', [docs['resume']], None)]
if not args.quick:
    cases += [('certifications', 'List certifications.', [docs['resume']], None),
              ('experience', 'Extract professional experience.', [docs['resume']], None),
              ('modules', 'List course modules.', [docs['course']], None),
              ('followup', 'Tell me more about that skill.', [docs['resume']], [{'role':'user','content':'Explain Python'},{'role':'assistant','content':'Python is listed as a technical skill.'}]),
              ('comparison', 'Compare course topics against resume skills.', list(docs.values()), None),
              ('missing', 'What is the salary?', [docs['resume']], None)]
if args.warm_only:
    cases = [('factual_first', 'What did Alex build at Example Labs?', [docs['resume']], None),
             ('factual_repeat', 'What did Alex build at Example Labs?', [docs['resume']], None)]
if args.cold:
    http_post('http://127.0.0.1:11434/api/generate', json={'model':rag.CHAT_MODEL,'keep_alive':0}, timeout=30).raise_for_status()
for name, query, selection, history in cases:
    active = {'case':name, 'question':query}
    start = time.perf_counter()
    try:
        with patch.object(requests, 'post', side_effect=timed_post), patch.object(rag, 'search_documents', side_effect=timed_search), patch.object(rag, 'rewrite_question', side_effect=timed_rewrite), patch.object(vectors, 'generate_embedding', side_effect=timed_embedding):
            result = rag.ask_question(query, documents=selection, history=history)
        active['answer'] = result['answer']
        active['performance'] = result.get('performance')
    except Exception as error:
        active['error'] = type(error).__name__ + ': ' + str(error)
    active['total_seconds'] = time.perf_counter() - start
    active['nonstream_http_requests'] = len(active.get('ollama', []))
    active['ai_requests'] = (active.get('performance') or {}).get('ai_requests', active['nonstream_http_requests'])
    records.append(active)
    (folder / (args.label + '.json')).write_text(json.dumps(records, indent=2), encoding='utf-8')
    print(json.dumps(active), flush=True)
