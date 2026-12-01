"""Extract available guarded execution telemetry without querying inference."""
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys

worker_dir = Path(sys.argv[1]); journal = Path(sys.argv[2]); out = Path(sys.argv[3])
root = json.loads((worker_dir / 'result.json').read_text())
log = journal.read_text()
load_times = [float(s) for s in sorted(set(re.findall(r'llama-server started in ([\d.]+) seconds', log)))]
valid_ctxs = re.findall(r'task\s+(\d+)\s+\| new prompt, n_ctx_slot = (\d+), .*?task\.n_tokens = (\d+)', log)
def nums(task, marker):
    m = re.search(rf'\btas[k]\s+{task}\s+\|\s+{marker}\s*=\s*([\d.]+) ms /\s+(\d+) tokens', log)
    return {'seconds': float(m[1])/1000, 'tokens': int(m[2])} if m else None
ctx = [dict(task=int(t), context_capacity_tokens=int(c), prompt_tokens=int(p),
            prompt_eval=nums(t, 'prompt eval time'), generation=nums(t,'eval time'),
            last_generation_progress=[int(x) for x in re.findall(rf'task\s+{t}\s+\| n_gen =\s+(\d+)',log)][-1:],
            canceled=bool(re.search(rf'cancel task, id_task = {t}\b',log))) for t,c,p in valid_ctxs]
statuses = [int(x) for x in re.findall(r'\[GIN\].*?\|\s*(\d+)\s*\|[^\n]*POST\s+"/v1/chat/completions"',log)]

def stamp(text):
    date, clock, zone = text.split()
    if '.' in clock:
        whole, frac = clock.split('.',1)
        clock=whole+'.'+frac[:6]
    return dt.datetime.fromisoformat(date+'T'+clock+zone).timestamp()

def events(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]

def contents(path):
    return json.loads(path.read_text())

outcome = []
first = None
for attempt in sorted(worker_dir.glob('local-*')) + sorted(worker_dir.glob('cloud-build')):
    record=contents(attempt/'worker.json') if (attempt/'worker.json').exists() else {}
    lines=attempt/'worker.jsonl'
    if not lines.exists(): continue
    tx=events(lines)
    callers=[r for r in tx if r.get('type')=='tool_use']
    edits=[]
    for r in callers:
        part=r.get('part',{}); state=part.get('state',{})
        if part.get('tool') in {'apply_patch','edit','write','patch','multiedit','replace'} and state.get('status')=='completed' and 'main.py' in json.dumps(state):
            edits.append({'tool':part.get('tool'),'timestamp_ms':state.get('time',{}).get('end',r['timestamp'])})
    first_completed = edits[0] if edits else None
    if first_completed:
        raw=subprocess.check_output(['stat','-c','%w',str(lines)],text=True).strip()
        if raw != '-': first_completed['seconds_from_worker_start_approx']=round(first_completed['timestamp_ms']/1000-stamp(raw),3)
        if first is None: first={'worker':attempt.name,**first_completed}
    requests=[]
    for event in events(attempt/'provider.jsonl') if (attempt/'provider.jsonl').exists() else ():
        if event['event']=='request': requests.append({'request':event})
        elif requests and event['event'] in {'headers','usage','finish','provider_error','transport'}:
            requests[-1].setdefault(event['event'],[]).append(event)
    outcome.append(dict(worker=attempt.name,first_tool_seconds=record.get('first_tool_seconds'),
                        completed_tools=[r.get('part',{}).get('tool') for r in callers],
                        first_completed_edit=first_completed,
                        patch_chars=len((attempt/'patch.diff').read_text()) if (attempt/'patch.diff').exists() else None,
                        local_requests=requests))
result=dict(load_seconds=load_times,request_context_and_timing=ctx,http_status_codes=statuses,
            gpu_layer_splits=re.findall(r'offloaded (\d+/\d+) layers to GPU',log),
            attempts=outcome,first_source_edit=first,guard_seconds=root['seconds'])
out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
