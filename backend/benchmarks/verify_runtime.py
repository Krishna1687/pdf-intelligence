"""Read-only preservation checks across an owned backend restart. No inference."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

import requests

ROOT=Path(__file__).resolve().parents[2]
record=ROOT/'.test-storage/runtime-preservation.json'
parser=argparse.ArgumentParser(); parser.add_argument('--record',action='store_true'); args=parser.parse_args()
base='http://127.0.0.1:8000'
def get(path):
    response=requests.get(base+path,timeout=20); response.raise_for_status(); return response
health=get('/api/health').json()
documents=get('/api/documents').json()['documents']
tables={}
with sqlite3.connect((ROOT/'storage/chat_history.db').as_uri()+'?mode=ro',uri=True) as connection:
    for table in ('conversations','messages'):
        rows=connection.execute(f'SELECT * FROM {table} ORDER BY id').fetchall()
        tables[table]={'rows':len(rows),'sha256':hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()}
files={}
for item in documents:
    name=item['document']; path=(ROOT/'storage/uploads'/name).resolve()
    assert path.parent==(ROOT/'storage/uploads').resolve()
    files[name]=hashlib.sha256(path.read_bytes()).hexdigest()
    encoded=requests.utils.quote(name,safe='')
    info=get('/api/documents/'+encoded+'/info').json()
    assert info['page_count']>0
    image=get('/api/documents/'+encoded+'/pages/1?width=600')
    assert image.content.startswith(b'\x89PNG')
snapshot={'documents':documents,'chunks':health['indexed_chunks'],'tables':tables,'files':files}
if args.record:
    record.parent.mkdir(parents=True,exist_ok=True)
    record.write_text(json.dumps(snapshot,indent=2),encoding='utf-8')
else:
    assert snapshot==json.loads(record.read_text(encoding='utf-8')),'Preservation snapshot differs; investigate before proceeding.'
print(json.dumps({'version':health['version'],'documents':len(documents),'chunks':health['indexed_chunks'],
                  'legacy_tables':{table:value['rows'] for table,value in tables.items()},
                  'pdf_info_and_render':'passed','preservation':'recorded' if args.record else 'passed'}))
