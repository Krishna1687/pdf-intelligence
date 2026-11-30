"""Short synthetic CPU tuning sweep. Run only when other benchmarks are idle."""
import json
import time
from pathlib import Path
import requests

folder = Path(__file__).resolve().parents[2] / '.test-storage' / 'turbo-benchmark'
folder.mkdir(parents=True, exist_ok=True)
variants = [({}, 'default-4096'), ({'num_thread':4,'num_batch':128}, 'threads4-batch128'),
            ({'num_thread':2,'num_batch':128}, 'threads2-batch128'),
            ({'num_thread':8,'num_batch':128}, 'threads8-batch128'),
            ({'num_thread':4,'num_batch':256}, 'threads4-batch256')]
records = []
for options, name in variants:
    start = time.perf_counter()
    response = requests.post('http://127.0.0.1:11434/api/chat', json={
        'model':'qwen2.5:3b', 'keep_alive':'10m', 'stream':True,
        'messages':[{'role':'system','content':'Use only the evidence. Give one short answer.'},
                    {'role':'user','content':'Evidence: The project tracks inventory using Python and SQL. What does the project do?'}],
        'options':{'temperature':0,'seed':42,'num_ctx':4096,'num_predict':48,**options}}, stream=True, timeout=(5,120))
    response.raise_for_status()
    first = None
    final = {}
    for line in response.iter_lines():
        if not line: continue
        part = json.loads(line)
        if part.get('message',{}).get('content') and first is None: first=time.perf_counter()-start
        if part.get('done'): final=part
    response.close()
    record={'variant':name,'options':options,'total_seconds':time.perf_counter()-start,'ttft_seconds':first,
            **{key:final.get(key) for key in ('load_duration','prompt_eval_count','prompt_eval_duration','eval_count','eval_duration')}}
    duration=final.get('eval_duration',0)/1e9
    record['tokens_per_second']=final.get('eval_count',0)/duration if duration else None
    records.append(record)
    (folder/'cpu-tuning.json').write_text(json.dumps(records,indent=2))
    print(json.dumps(record),flush=True)
