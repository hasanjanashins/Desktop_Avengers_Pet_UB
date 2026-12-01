import json
import sqlite3
import sys
import time
from pathlib import Path

p=Path(sys.argv[1])
db=Path(sys.argv[2]); conn=sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)
def load(f): return json.loads(f.read_text())
results=[]
local=[]
review=[]
for invocation in ('adaptive','correction'):
    log=p/f'{invocation}.stdout'
    if not log.exists():
        continue
    directory=Path(log.read_text().splitlines()[0].removeprefix('HAT evidence: '))
    result=load(directory/'result.json')
    results.append(result)
    for a in result['attempts']:
        if a['kind']=='local':
            local.append({k:a[k] for k in ('runtime_models','runtime_verified','seconds','first_source_edit_seconds','provider_usage','gates','exit')})
        elif a['kind']=='cloud-review':
            lines=list(map(json.loads,(directory/'cloud-review'/'worker.jsonl').read_text().splitlines()))
            ids={r.get('sessionID') for r in lines}-{None}
            models=[json.loads(x[0]) for sid in ids if (x:=conn.execute('SELECT model FROM session_v2 WHERE id=?',(sid,)).fetchone())]
            review.append({'models':models,'verdict':[r['part']['text'] for r in lines if r.get('type')=='text'][-1:],'seconds':a['seconds'],'step_tokens':a['step_tokens']})
cloud=load(p/'cloud-build-metrics.json')
finished=int(time.time())
print(json.dumps({'runs':[{'evidence':r['evidence'],'accepted':r['accepted'],'seconds':r['seconds'],'automatic_corrections':r['corrective_attempts']} for r in results],
                  'local_attempts':local,'local_worker_seconds':sum(a['seconds'] for a in local),
                  'review':review,'cloud_test_prep':cloud,
                  'cloud_fallbacks':sum(a['kind']=='cloud-build' for r in results for a in r['attempts']),
                  'interactive_permission_requests_observed':sum(r['permission_requests_observed'] for r in results)+sum(a['permission_events'] for a in cloud),
                  'measured_total_seconds':finished-int((p/'start.epoch').read_text())},indent=2))
