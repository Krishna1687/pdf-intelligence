"""Synthetic-only real Ollama benchmark; does not use production storage.

Defaults to Fast/Deep summary, explanations at three levels, notes and cache.
--quick runs just one beginner explanation plus its cached repeat.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend'))
folder=ROOT/'.test-storage/hybrid-learning'
os.environ['PDF_INTELLIGENCE_STORAGE']=str(folder)
parser=argparse.ArgumentParser()
parser.add_argument('--quick',action='store_true')
parser.add_argument('--case',action='append',dest='cases')
parser.add_argument('--label',default='benchmark')
parser.add_argument('--concept',default='queue')
args=parser.parse_args()

import pymupdf
from services.document_manager import upload_document
from services.learning import generate_artifact
from services.semantic_learning import generate_semantic, concept_candidates
from services import rag_engine as rag

folder.mkdir(parents=True,exist_ok=True)
manifest=folder/'fixture.json'
if not manifest.exists():
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50,50),'OVERVIEW\nCedar is a local telemetry system.\nQUEUE\nA queue is defined as an ordered event buffer.\nThe collector sends events to the queue.\nThe queue uses SQLite for durable storage.\nFor example, a sensor sends a temperature event to the collector.\nRETENTION\nThe queue retains events for 72 hours.')
        doc=upload_document('Hybrid Technical Report.pdf',pdf.tobytes())['document']
    manifest.write_text(json.dumps({'document':doc}))
doc=json.loads(manifest.read_text())['document']
records=[]
raw_records=[]
active_label=''
original_call=rag.call_ollama
def traced_call(*call_args,**kwargs):
    raw=original_call(*call_args,**kwargs)
    raw_records.append({'case':active_label,'raw':raw})
    (folder/(args.label+'-raw.json')).write_text(json.dumps(raw_records,indent=2),encoding='utf-8')
    return raw
rag.call_ollama=traced_call
failures=[]
def run(label,action):
    global active_label
    active_label=label
    start=time.perf_counter()
    stages=[]
    result=action(lambda *event: stages.append(event))
    record={'case':label,'seconds':time.perf_counter()-start,'stages':stages,'result':result}
    records.append(record)
    (folder/(args.label+'.json')).write_text(json.dumps(records,indent=2),encoding='utf-8')
    print(json.dumps({'case':label,'seconds':record['seconds'],'cached':result['cached'],'calls':result['generation_requests'],
                      'fallback':result.get('validation_fallback_groups'),'answer':result['answer'],'performance':result.get('performance')}),flush=True)
    assert all(source['document']==doc for source in result['sources'])
    return result

for kind in ['summary','concepts','notes']:
    result=run('fast_'+kind,lambda progress,k=kind:generate_artifact([doc],kind=k,progress=progress))
    assert result['generation_requests']==0
    if kind=='concepts': assert any(item['label'].casefold()=='queue' for item in concept_candidates(result['sources']))
for level in ['beginner'] if args.quick else ['beginner','intermediate','advanced']:
    if args.cases and 'deep_explain_'+level not in args.cases: continue
    result=run('deep_explain_'+level,lambda progress,l=level:generate_semantic([doc],kind='explain',concept=args.concept,level=l,progress=progress))
    if result['validation_fallback_groups']: failures.append('deep_explain_'+level)
    assert 'Document facts' in result['answer']
    repeated=run('cached_explain_'+level,lambda progress,l=level:generate_semantic([doc],kind='explain',concept=args.concept,level=l,progress=progress))
    if result['validation_fallback_groups']:
        assert not repeated['cached'], 'Unvalidated fallback must not populate the semantic cache'
    else:
        assert repeated['cached'] and repeated['generation_requests']==0
if not args.quick:
    for kind,mode in [('summary','quick'),('summary','detailed'),('summary','sections'),('notes','quick'),('relationships','quick')]:
        if args.cases and 'deep_'+kind+'_'+mode not in args.cases: continue
        result=run('deep_'+kind+'_'+mode,lambda progress,k=kind,m=mode:generate_semantic([doc],kind=k,mode=m,progress=progress))
        if result['validation_fallback_groups']: failures.append('deep_'+kind+'_'+mode)
print('Hybrid benchmark finished. Semantic fallback cases: '+json.dumps(failures),flush=True)
raise SystemExit(1 if failures else 0)
