"""Synthetic HTTP acceptance + real Ollama timings on isolated port 18001.

--prepare creates only .test-storage/quiz-acceptance fixtures. Start the existing
launcher with that storage and port 18001, then run without --prepare.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
folder=ROOT/'.test-storage/quiz-acceptance'
parser=argparse.ArgumentParser(); parser.add_argument('--prepare',action='store_true'); args=parser.parse_args()
if args.prepare:
    os.environ['PDF_INTELLIGENCE_STORAGE']=str(folder)
    sys.path.insert(0,str(ROOT/'backend'))
    import pymupdf
    from services.document_manager import upload_document
    folder.mkdir(parents=True,exist_ok=True)
    with pymupdf.open() as pdf:
        for value in ['DEFINITIONS\nA queue is defined as an ordered event buffer.\nA sensor is defined as a measurement device.\nA ledger is defined as an account record.',
                      'RELATIONSHIPS\nThe collector uses Rust and SQLite.\nThe queue retains events for 72 hours.\nThe sensor sends measurements to the controller.',
                      'CONTROL\nIf pressure exceeds 80 kPa, the controller opens the relief valve.\nIf pressure falls below 60 kPa, the controller closes the relief valve.']:
            pdf.new_page().insert_text((50,50),value)
        doc=upload_document('Quiz Acceptance Technical Report.pdf',pdf.tobytes())['document']
    (folder/'fixture.json').write_text(json.dumps({'document':doc}),encoding='utf-8')
    print('Prepared synthetic quiz fixture: '+doc); raise SystemExit(0)

import requests
BASE='http://127.0.0.1:18001'
doc=json.loads((folder/'fixture.json').read_text())['document']
records=[]; checks=0

def request(method,path,**kwargs):
    response=requests.request(method,BASE+path,timeout=20,**kwargs)
    response.raise_for_status(); return response.json()


def record(case,value):
    records.append({'case':case,**value})
    (folder/'http-results.json').write_text(json.dumps(records,indent=2),encoding='utf-8')
    print(json.dumps({'case':case,**{key:value[key] for key in ('seconds','generation_requests','question_count','cached') if key in value}}),flush=True)


def start(**kwargs):
    return request('POST','/api/quiz/jobs',json={'documents':[doc],'topics':[],'count':5,'type':'mcq','difficulty':'beginner','mode':'fast',**kwargs})['id']


def wait(identifier):
    deadline=time.monotonic()+620
    while time.monotonic()<deadline:
        state=request('GET','/api/quiz/jobs/'+identifier)
        if state['status']!='running': return state
        time.sleep(.1)
    raise AssertionError('Job timeout')


def run(case,**kwargs):
    global checks
    began=time.perf_counter(); identifier=start(**kwargs); state=wait(identifier)
    assert state['status']=='complete',state
    bank=state['result']; assert 'questions' not in bank and 'answer' not in json.dumps(bank); checks+=1
    record(case,{'seconds':time.perf_counter()-began,**bank})
    session=request('POST',f'/api/quiz/jobs/{identifier}/start')
    assert all(not {'answer','source','explanation','rubric','quote'} & set(q) for q in session['questions']); checks+=1
    assert len(session['questions'])==bank['question_count']>0
    return session


request('GET','/api/health')
topics=request('POST','/api/quiz/topics',json={'documents':[doc]})
assert topics['topics'] and topics['generation_requests']==0; checks+=1
sessions={}
for kind in ['mcq','true_false','blank','short']:
    sessions[kind]=run('fast_'+kind,type=kind)
    assert records[-1]['generation_requests']==0
run('fast_mcq_cached')
assert records[-1]['cached'] and records[-1]['generation_requests']==0; checks+=1
run('fast_advanced',difficulty='advanced',type='short')
for difficulty in ['beginner','advanced']:
    run('deep_'+difficulty,mode='deep',difficulty=difficulty,type='short')
    assert records[-1]['generation_requests']>=1
    run('deep_'+difficulty+'_cached',mode='deep',difficulty=difficulty,type='short')
    assert records[-1]['cached'] and records[-1]['generation_requests']==0; checks+=1

# Submit one known source completion, an alternative requiring manual review,
# leave one unanswered, then verify durable resume and private-to-review boundary.
session=sessions['blank']; identifier=session['id']
question=session['questions'][0]
answer={'queue':'an ordered event buffer','sensor':'a measurement device','ledger':'an account record'}
value=next(value for key,value in answer.items() if key in question['prompt'].casefold())
session=request('PATCH','/api/quiz/sessions/'+identifier,json={'revision':session['revision'],'current_index':1,'question_id':question['id'],'answer':value.upper()+'.'})
resumed=request('GET','/api/quiz/sessions/'+identifier)
assert resumed['answers']==session['answers'] and resumed['current_index']==1; checks+=1
session=request('PATCH','/api/quiz/sessions/'+identifier,json={'revision':session['revision'],'current_index':2,'question_id':session['questions'][1]['id'],'answer':'possible alternative wording'})
final=request('POST','/api/quiz/sessions/'+identifier+'/finish',json={'revision':session['revision']})
assert final['results']['correct']==1 and final['results']['review']==1 and final['results']['unanswered']==1
assert final['results']['score_percent'] is None; checks+=1
for item in final['results']['reviews']:
    assert item['quote'] in item['source']['text'] and item['source']['document']==doc
    info=request('GET','/api/documents/'+requests.utils.quote(doc,safe='')+'/info')
    assert 1<=item['source']['page']<=info['page_count']; checks+=1
record('completed_review',{'assessment':final})
reviewed=request('POST','/api/quiz/sessions/'+identifier+'/review',json={'revision':final['revision'],'question_id':final['questions'][1]['id'],'credit':0.5})
assert reviewed['results']['review']==0 and reviewed['results']['partial']==1 and reviewed['results']['score_percent']==50; checks+=1
assert request('GET','/api/quiz/sessions/'+identifier)['results']==reviewed['results']; checks+=1
record('manual_review',{'assessment':reviewed})

# Explicit uncached in-flight Deep cancellation and shared processing lock.
identifier=start(mode='deep',difficulty='intermediate',type='short')
deadline=time.monotonic()+20
while time.monotonic()<deadline:
    state=request('GET','/api/quiz/jobs/'+identifier)
    if state['stage'].startswith('Planning'): break
    assert state['status']=='running',state
    time.sleep(.05)
else: raise AssertionError('No generation progress')
time.sleep(.75)
duplicate=requests.post(BASE+'/api/quiz/jobs',json={'documents':[doc]},timeout=15)
assert duplicate.status_code==429; checks+=1
began=time.perf_counter(); request('POST','/api/quiz/jobs/'+identifier+'/cancel')
assert wait(identifier)['status']=='cancelled'; checks+=1
record('cancel',{'seconds':time.perf_counter()-began})
run('fast_after_cancel',type='true_false')
learn=request('POST','/api/learning/jobs',json={'documents':[doc],'kind':'summary'})
deadline=time.monotonic()+20
while time.monotonic()<deadline:
    state=request('GET','/api/learning/jobs/'+learn['id'])
    if state['status']!='running': break
    time.sleep(.05)
assert state['status']=='complete' and state['result']['generation_requests']==0; checks+=1
record('acceptance',{'checks':checks,'result':'passed'})
print('HTTP quiz acceptance passed: '+str(checks)+' checks',flush=True)
