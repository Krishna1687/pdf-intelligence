"""HTTP acceptance on the existing synthetic corpus at port 18001 only."""
import json
from pathlib import Path
import re
import time
import requests

ROOT = Path(__file__).resolve().parents[2]
BASE = 'http://127.0.0.1:18001'
folder = ROOT / '.test-storage' / 'learning-foundation'
folder.mkdir(parents=True,exist_ok=True)
library = requests.get(BASE+'/api/documents',timeout=10).json()['documents']
docs = {doc['original_filename']:doc['document'] for doc in library}
records = []
for name, kind, mode in [
    ('Technical Report.pdf','summary','quick'), ('Technical Report.pdf','summary','quick'),
    ('Technical Report.pdf','summary','detailed'), ('Technical Report.pdf','summary','sections'),
    ('Technical Report.pdf','concepts','quick'), ('Technical Report.pdf','notes','quick'),
    ('Operations Memo.pdf','summary','quick'), ('Acceptance Resume.pdf','notes','quick'),
    ('Long Report.pdf','summary','quick'), ('Long Report.pdf','notes','quick')]:
    started=time.perf_counter()
    response=requests.post(BASE+'/api/learning/jobs',json={'documents':[docs[name]],'kind':kind,'mode':mode},timeout=10)
    response.raise_for_status()
    identifier=response.json()['id']
    states=[]
    for attempt in range(100):
        response=requests.get(BASE+'/api/learning/jobs/'+identifier,timeout=10)
        response.raise_for_status()
        state=response.json()
        states.append(state['status'])
        if state['status']!='running': break
        time.sleep(.02)
    assert state['status']=='complete',state
    result=state['result']
    assert all(source['document']==docs[name] for source in result['sources'])
    assert result['generation_requests']==0
    assert all(1<=int(n)<=len(result['sources']) for n in re.findall(r'\[Source (\d+)\]',result['answer']))
    if name=='Technical Report.pdf':
        assert result['coverage'][0]['readable_pages']==[1,2,3]
        assert '45 seconds' in result['answer'],result['answer']
        if mode=='detailed' or kind in {'concepts','notes'}: assert '225' in result['answer']
        assert '14 days' not in result['answer']
    if name=='Operations Memo.pdf':
        assert '14 days' in result['answer']
        assert '72 hours' not in result['answer']
    if name=='Long Report.pdf':
        assert len(result['coverage'][0]['readable_pages'])==40
        assert 'CEDAR-040' in result['answer']
    record={'document':name,'kind':kind,'mode':mode,'http_ms':(time.perf_counter()-started)*1000,
            'processing_ms':result['elapsed_ms'],'cached':result['cached'],'sections':result['sections'],
            'readable_pages':len(result['coverage'][0]['readable_pages']),'states':states}
    records.append(record)
    (folder/'acceptance.json').write_text(json.dumps(records,indent=2))
    print(json.dumps(record),flush=True)
assert records[1]['cached']
for selected in [[], ['missing.pdf']]:
    response=requests.post(BASE+'/api/learning/jobs',json={'documents':selected},timeout=10)
    assert response.status_code in {409,422},response.text
def wait_for_job(identifier):
    for _ in range(200):
        response=requests.get(BASE+'/api/learning/jobs/'+identifier,timeout=10)
        response.raise_for_status()
        state=response.json()
        if state['status']!='running': return state
        time.sleep(.01)
    raise AssertionError('Learning job did not terminate')

started=time.perf_counter()
response=requests.post(BASE+'/api/learning/jobs',json={'documents':[docs['Long Report.pdf']], 'kind':'summary','mode':'detailed'},timeout=10)
response.raise_for_status()
identifier=response.json()['id']
cancel=requests.post(BASE+'/api/learning/jobs/'+identifier+'/cancel',timeout=10)
cancel.raise_for_status()
state=wait_for_job(identifier)
assert state['status']=='cancelled' and 'result' not in state,state
records.append({'case':'real cancellation','http_ms':(time.perf_counter()-started)*1000,'status':state['status']})
response=requests.post(BASE+'/api/learning/jobs',json={'documents':[docs['Technical Report.pdf'],docs['Operations Memo.pdf']], 'kind':'notes'},timeout=10)
response.raise_for_status()
state=wait_for_job(response.json()['id'])
assert state['status']=='complete',state
assert {source['document'] for source in state['result']['sources']}=={docs['Technical Report.pdf'],docs['Operations Memo.pdf']}
assert '72 hours' in state['result']['answer'] and '14 days' in state['result']['answer']
records.append({'case':'recovery and selected pair','status':state['status'],'processing_ms':state['result']['elapsed_ms']})
(folder/'acceptance.json').write_text(json.dumps(records,indent=2))
print(json.dumps(records[-2:]),flush=True)
print('10 artifact cases, 2 invalid-scope checks, real cancellation and selected-pair recovery passed.',flush=True)
