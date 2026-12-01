"""Real HTTP hybrid smoke against isolated synthetic server on port 18001."""
import json
from pathlib import Path
import time
import requests

BASE='http://127.0.0.1:18001'
ROOT=Path(__file__).resolve().parents[2]
folder=ROOT/'.test-storage/hybrid-learning'
doc=json.loads((folder/'fixture.json').read_text())['document']
record={}

def start(**kwargs):
    response=requests.post(BASE+'/api/learning/jobs',json={'documents':[doc],**kwargs},timeout=15)
    response.raise_for_status()
    return response.json()['id']

def status(identifier):
    response=requests.get(BASE+'/api/learning/jobs/'+identifier,timeout=15)
    response.raise_for_status()
    return response.json()

def finish(identifier):
    deadline=time.monotonic()+620
    stages=[]
    while time.monotonic()<deadline:
        state=status(identifier)
        if state['stage'] not in stages: stages.append(state['stage'])
        if state['status']!='running': return state,stages
        time.sleep(.1)
    raise AssertionError('Job exceeded acceptance timeout')

fast,_=finish(start(kind='concepts'))
assert fast['status']=='complete'
assert fast['result']['generation_requests']==0
assert any(item['label'].casefold()=='queue' for item in fast['result']['concepts'])
record['fast_concepts_zero_generation']=True

identifier=start(kind='notes',learning_mode='deep')
deadline=time.monotonic()+15
while time.monotonic()<deadline:
    state=status(identifier)
    if state['stage'].startswith('Generating grounded'): break
    time.sleep(.02)
assert state['status']=='running',state
time.sleep(.75)  # Exercise cancellation after the local model request has begun.
duplicate=requests.post(BASE+'/api/learning/jobs',json={'documents':[doc]},timeout=15)
assert duplicate.status_code==429
chat=requests.post(BASE+'/api/chat',json={'question':'List skills','documents':[doc]},timeout=15)
assert chat.status_code==429
started=time.perf_counter()
response=requests.post(BASE+'/api/learning/jobs/'+identifier+'/cancel',timeout=15)
response.raise_for_status()
cancelled,stages=finish(identifier)
assert cancelled['status']=='cancelled' and 'result' not in cancelled,cancelled
record['cancel_seconds']=time.perf_counter()-started
record['duplicate_and_chat_busy_rejected']=True

started=time.perf_counter()
deep,stages=finish(start(kind='explain',concept='queue',learning_mode='deep',level='beginner'))
assert deep['status']=='complete',deep
assert deep['result']['generation_requests']==1
assert deep['result']['validation_fallback_groups']==0
assert all(source['document']==doc for source in deep['result']['sources'])
assert deep['result']['grounded_claims']
for group in deep['result']['grounded_claims']:
    for item in group['items']:
        source=deep['result']['sources'][item['source_id']-1]
        assert item['quote'].casefold() in source['text'].casefold()
record['deep_seconds']=time.perf_counter()-started
record['stages']=stages
record['result']=deep['result']
started=time.perf_counter()
cached,_=finish(start(kind='explain',concept='queue',learning_mode='deep',level='beginner'))
assert cached['result']['cached'] and cached['result']['generation_requests']==0
record['cached_seconds']=time.perf_counter()-started
(folder/'http-smoke.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
print(json.dumps({key:value for key,value in record.items() if key!='result'}),flush=True)
print('Hybrid HTTP grounding, cache, cancellation and failure recovery passed.',flush=True)
