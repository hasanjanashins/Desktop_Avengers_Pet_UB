import json
import sqlite3
import sys
import time
from pathlib import Path
p=Path(sys.argv[1]); db=Path(sys.argv[2]); conn=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True); conn.row_factory=sqlite3.Row

def tokens(t):
    return {**{k:sum(x.get(k,0) for x in t) for k in ('input','output','reasoning')}, 'cache_read':sum(x.get('cache',{}).get('read',0) for x in t), 'cache_write':sum(x.get('cache',{}).get('write',0) for x in t)} if t else None

def cloud(a,d,kind):
    rows=list(map(json.loads,(d/kind/'worker.jsonl').read_text().splitlines()))
    ids={r.get('sessionID') for r in rows}-{None}
    model = [json.loads(x['model']) for i in ids if (x:=conn.execute('select model from session_v2 where id=?',(i,)).fetchone())]
    return dict(runtime=model, seconds=a['seconds'], step_tokens=tokens(a['step_tokens']), verdict=[r['part']['text'] for r in rows if r.get('type')=='text'][-1] if kind=='cloud-review' else None)

def run(m):
    lines=m.read_text().splitlines(); d=Path(lines[0].removeprefix('HAT evidence: ')); r=json.loads((d/'result.json').read_text())
    loc=[]; clouds=[]
    for a in r['attempts']:
        if a['kind']=='local':
            tok={k:sum(q[k] for q in a['requests'] if q[k] is not None) for k in ('prompt_tokens','completion_tokens')}
            timed_out_only=a['halt']=='timeout' and a['runtime_verified'] and not a['denied'] and a['gates'] is not None and a['gates']['ok']
            loc.append(dict(model=a['runtime_models'], runtime_verified=a['runtime_verified'], first_edit=a['first_source_edit_seconds'], worker_seconds=a['seconds'], provider_tokens_recorded=tok, usage_requests=a['usage_records'], provider_requests=a['provider_requests'], rejected_for_timeout_despite_green_gates=timed_out_only, exit=a['exit'], gates=a['gates']))
        else:
            clouds.append(dict(kind=a['kind'],**cloud(a,d,a['kind'])))
    return dict(evidence=str(d), selected_model=r['selected_model'], local=loc, cloud=clouds, accepted=r['accepted'], promoted=r['promoted'], corrections=r['corrective_attempts'], cloud_fallbacks=sum(a['kind']=='cloud-build' for a in r['attempts']), permission_requests=r['permission_requests_observed'], elapsed=r['seconds'])

start,finish=[int((p/f'cloud-prep-{n}.epoch').read_text())*1000 for n in ('start','finish')]; prep=[]
rows=conn.execute("""SELECT id, agent, model, time_created, time_updated, tokens_input, tokens_output, tokens_reasoning, tokens_cache_read, tokens_cache_write
FROM session_v2 WHERE title=? AND directory=? AND time_created BETWEEN ? AND ?""", ('HAT cloud task',str(Path.cwd()),start,finish)).fetchall()
for r in rows:
    if any(conn.execute(f'SELECT 1 FROM {x} WHERE session_id=? AND instr(data, ?) > 0 LIMIT 1', (r['id'],'DR-05 Desktop-PokemonPet')).fetchone() for x in ('session_part','session_message')):
        prep.append(dict(r, permission_events=conn.execute("SELECT count(*) FROM session_part WHERE session_id=? AND lower(type) LIKE '%permission%'",(r['id'],)).fetchone()[0]))
letters={k:[run(f) for f in sorted(p.glob(f'{k}*adaptive.stdout')) if f.read_text().startswith('HAT evidence: ')] for k in 'ABC'}
print(json.dumps(dict(phases=letters, cloud_preparation=prep, measured_total_seconds=int(time.time())-int((p/'start.epoch').read_text())),indent=2))
