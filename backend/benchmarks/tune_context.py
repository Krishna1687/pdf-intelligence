"""Measure context settings without changing defaults globally."""
import json
import subprocess
import time
from pathlib import Path
import requests

root = Path(__file__).resolve().parents[2]
folder = root / '.test-storage' / 'turbo-benchmark'
records=[]
for context in (4096, 2048):
    for phase in ('first','warm_repeat'):
        start=time.perf_counter()
        response=requests.post('http://127.0.0.1:11434/api/chat',json={
            'model':'qwen2.5:3b','stream':True,'keep_alive':'5m',
            'messages':[{'role':'system','content':'Answer only using evidence. Cite [Source 1]. Give one short sentence.'},
                        {'role':'user','content':'[Source 1] A synthetic project uses Python and SQL to track stock levels, validate item identifiers and generate weekly inventory reports. '*5+'\nQuestion: What does the project track?'}],
            'options':{'num_ctx':context,'num_predict':32,'temperature':0}},stream=True,timeout=(5,120))
        response.raise_for_status()
        first=None
        final={}
        for line in response.iter_lines():
            if not line: continue
            part=json.loads(line)
            if part.get('message',{}).get('content') and first is None: first=time.perf_counter()-start
            if part.get('done'): final=part
        response.close()
        item={'num_ctx':context,'phase':phase,'total_seconds':time.perf_counter()-start,'ttft_seconds':first,
              **{key:final.get(key) for key in ('load_duration','prompt_eval_count','prompt_eval_duration','eval_count','eval_duration')}}
        item['tokens_per_second']=final.get('eval_count',0)/(final.get('eval_duration',1)/1e9)
        records.append(item)
        (folder/'context-tuning.json').write_text(json.dumps(records,indent=2))
        print(json.dumps(item),flush=True)
# Measure the original strict validator as a pure function on synthetic evidence.
import ast
old=subprocess.check_output(['git','show','57dea06:backend/services/rag_engine.py'],cwd=root,text=True)
node=next(node for node in ast.parse(old).body if isinstance(node,ast.FunctionDef) and node.name=='validate_answer')
space={'json':json,'re':__import__('re')}
exec(compile(ast.Module(body=[node],type_ignores=[]),'<baseline-validator>','exec'),space)
payload=json.dumps({'answer':'Python is listed. [Source 1]','evidence':[{'source_id':1,'quote':'Python, SQL'}]})
start=time.perf_counter()
for _ in range(1000): space['validate_answer'](payload,[{'text':'Python, SQL'}])
result={'samples':1000,'mean_validation_ms':(time.perf_counter()-start),'note':'1000 iterations: elapsed seconds numerically equals mean milliseconds; isolated microbenchmark, not original request timing.'}
(folder/'baseline-validation.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result),flush=True)
