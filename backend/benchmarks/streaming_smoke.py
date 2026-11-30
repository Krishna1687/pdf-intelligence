"""Real local HTTP streaming/cancellation acceptance against synthetic server."""
import json
import time
from pathlib import Path
from threading import Thread, Event
from uuid import uuid4
import requests

root=Path(__file__).resolve().parents[2]
folder=root/'.test-storage'/'turbo-benchmark'
docs=json.loads((folder/'fixtures.json').read_text())
base='http://127.0.0.1:18000'
response=requests.post(base+'/api/conversations',json={'documents':[docs['resume']]},timeout=10)
response.raise_for_status()
identifier=response.json()['id']
start=time.perf_counter()
events=[]
first_visible=None
with requests.post(base+f'/api/conversations/{identifier}/chat/stream',json={'question':'What did Alex build at Example Labs?','mode':'balanced'},stream=True,timeout=(5,120)) as response:
    response.raise_for_status()
    for line in response.iter_lines():
        if not line: continue
        event=json.loads(line)
        if event['type']=='token' and first_visible is None: first_visible=time.perf_counter()-start
        events.append(event)
final=next(event for event in events if event['type']=='final')
assert not final['answer'].startswith('I could not validate'), final['answer']
preview=''.join(event.get('text','') for event in events if event['type']=='token')
assert preview and not preview.lstrip().startswith('{'), preview
assert final['performance']['validation_status']=='citations_checked'
assert len(requests.get(base+f'/api/conversations/{identifier}',timeout=10).json()['messages'])==2
record={'total_seconds':time.perf_counter()-start,'first_visible_seconds':first_visible,
        'token_events':sum(event['type']=='token' for event in events),
        'stages':[event['stage'] for event in events if event['type']=='stage'],
        'performance':final['performance']}

started=Event()
request_id=str(uuid4())
errors=[]
def consume():
    try:
        with requests.post(base+f'/api/conversations/{identifier}/chat/stream',json={'question':'Explain in detail the inventory project and the role of each technology.','mode':'deep','request_id':request_id},stream=True,timeout=(5,120)) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line and json.loads(line)['type']=='token': started.set()
    except Exception as error: errors.append(type(error).__name__)
thread=Thread(target=consume)
thread.start()
assert started.wait(45), 'No real generation token arrived for cancellation test'
start=time.perf_counter()
cancel=requests.post(base+f'/api/conversations/{identifier}/requests/{request_id}/cancel',timeout=10)
cancel.raise_for_status()
thread.join(10)
assert not thread.is_alive(), 'Generation stream did not stop'
assert not errors, errors
saved=requests.get(base+f'/api/conversations/{identifier}',timeout=10).json()['messages']
assert len(saved)==2, 'A cancelled exchange was persisted'
record['cancellation_seconds']=time.perf_counter()-start
record['cancelled_exchange_saved']=False
(folder/'streaming-smoke.json').write_text(json.dumps(record,indent=2))
print(json.dumps(record),flush=True)
