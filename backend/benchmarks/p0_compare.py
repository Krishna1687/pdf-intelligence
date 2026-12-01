"""Sequential ABBA comparison on identical synthetic evidence and Ollama settings.

No production storage. --cold unloads Qwen before each cold observation.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument('--baseline', type=Path, default=ROOT / '.test-storage/p0-baseline')
parser.add_argument('--worker', type=Path)
parser.add_argument('--cold', action='store_true')
args = parser.parse_args()
folder = ROOT / '.test-storage/p0-finalization'
os.environ['PDF_INTELLIGENCE_STORAGE'] = str(folder)

if args.worker:
    sys.path.insert(0, str(args.worker / 'backend'))
    import requests
    from services import rag_engine as rag, cache
    manifest = json.loads((folder / 'fixture.json').read_text())
    raw_call = rag.call_ollama
    captures = []
    def capture(system, prompt, **kwargs):
        captures.append(hashlib.sha256(json.dumps([system, prompt, kwargs.get('response_format'), kwargs.get('max_tokens')], sort_keys=True).encode()).hexdigest())
        return raw_call(system, prompt, **kwargs)
    if args.cold:
        requests.post('http://127.0.0.1:11434/api/generate', json={'model':rag.CHAT_MODEL, 'keep_alive':0}, timeout=30).raise_for_status()
    else:
        # Warm the exact runner and prompt before measurements; excluded below.
        rag.ask_question('What did Alex build at Example Labs?', documents=[manifest['document']])
    cache.invalidate()
    records = []
    with patch.object(rag, 'call_ollama', side_effect=capture):
        for question in ['What did Alex build at Example Labs?', 'What did Alex build at Example Labs?', 'List technical skills', 'List technical skills']:
            start = time.perf_counter()
            result = rag.ask_question(question, documents=[manifest['document']])
            assert 'inventory API' in result['answer'] if 'build' in question else 'Python' in result['answer'], result
            records.append({'question':question, 'wall_ms':(time.perf_counter()-start)*1000, **result})
    print('RESULT ' + json.dumps({'source':str(args.worker), 'cold':args.cold, 'prompt_hashes':captures, 'records':records}), flush=True)
    raise SystemExit(0)

sys.path.insert(0, str(ROOT / 'backend'))
import pymupdf
from services.document_manager import upload_document
folder.mkdir(parents=True, exist_ok=True)
if not (folder / 'fixture.json').exists():
    with pymupdf.open() as doc:
        doc.new_page().insert_text((50, 50), 'SYNTHETIC RESUME\nTECHNICAL SKILLS\nPython, SQL, Docker, Git\nPROFESSIONAL EXPERIENCE\nAlex Example, Example Labs, 2023-2025\nBuilt an internal inventory API using Python and SQL.')
        result = upload_document('Equivalent Resume.pdf', doc.tobytes())
    (folder / 'fixture.json').write_text(json.dumps(result))
records = []
order = [(args.baseline,False),(ROOT,False),(ROOT,False),(args.baseline,False)]
if args.cold:
    order += [(args.baseline,True),(ROOT,True)]
for source, cold in order:
    output = subprocess.check_output([sys.executable, str(Path(__file__).resolve()), '--worker', str(source), *(['--cold'] if cold else [])], text=True, env=os.environ.copy())
    record = json.loads(next(line[7:] for line in output.splitlines() if line.startswith('RESULT ')))
    records.append(record)
    (folder / 'comparison.json').write_text(json.dumps(records, indent=2))
    print(json.dumps({'source':str(source), 'cold':cold, 'wall_ms':[round(r['wall_ms'],2) for r in record['records']], 'generation_ms':[r['performance']['generation_ms'] for r in record['records'][:2]], 'hashes':record['prompt_hashes']}), flush=True)
assert len({h for r in records for h in r['prompt_hashes']}) == 1, 'Evidence/prompt mismatch invalidates comparison'
print('All measured generation prompts match.', flush=True)
