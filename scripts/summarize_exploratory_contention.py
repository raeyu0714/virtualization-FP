#!/usr/bin/env python3
"""Export concise CSV/JSONL summaries for the exploratory contention pilots."""
import csv, json, pathlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE=ROOT/'experiments/trace-bottleneck-validation-20261128'
rows=[]; samples=[]
for result in sorted(BASE.glob('exploratory-*/results.json')):
    data=json.loads(result.read_text()); condition=data.get('condition',{})
    peaks={}; exits=[]
    for worker in data.get('workers',[]):
        exits.append(worker.get('exit_code',-1)==0)
    for row in data.get('samples',[]):
        for role,worker in row.get('workers',{}).items():
            snap=worker.get('snapshot') or {}
            peak=snap.get('memory_peak')
            if peak is not None: peaks[role]=max(peaks.get(role,0),peak)
        samples.append({'condition':result.parent.name,**row})
    parent_peak=max((x.get('parent',{}).get('memory_peak') or 0 for x in data.get('samples',[])),default=0)
    max_overlap=max((len(x.get('workers',{})) for x in data.get('samples',[])),default=0)
    last=data.get('samples',[])[-1].get('parent',{}) if data.get('samples') else {}
    rows.append({'condition':result.parent.name,'budget_mb':condition.get('budget_mb'),'policy':condition.get('policy'),
                 'makespan_seconds':data.get('makespan_seconds'),'successful_workers':sum(exits),'workers':len(exits),
                 'successful_throughput_per_s':data.get('successful_throughput'),'max_overlap':max_overlap,
                 'parent_peak_bytes':parent_peak,'parent_final_events':json.dumps(last.get('memory_events',{}),sort_keys=True),
                 'worker_peaks_bytes':json.dumps(peaks,sort_keys=True),'timeout_hit':data.get('timeout_hit')})
with (BASE/'summary.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else []); w.writeheader(); w.writerows(rows)
with (BASE/'samples.jsonl').open('w') as f:
    for row in samples: f.write(json.dumps(row,sort_keys=True)+'\n')
with (BASE/'summary.jsonl').open('w') as f:
    for row in rows: f.write(json.dumps(row,sort_keys=True)+'\n')
