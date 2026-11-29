#!/usr/bin/env python3
import csv,json,pathlib,re,statistics,math
P=pathlib.Path(__file__).resolve().parent;R=P.parent; status=json.loads((P/'remote/status.json').read_text()); old={'G0':R/'p431-final-g0-20261129/live/20261129T225714-f77152c8','G1':R/'p431-g123-pilots-20261129/live/20261129T231158-747cc5be','G2':R/'p431-g123-pilots-20261129/live/20261129T231543-ab52b5ae','G3':R/'p431-g123-pilots-20261129/live/20261129T231729-67e956a7'}
cases=[(1,k,v) for k,v in old.items()]
for e in status['batches']:
 if e.get('manifest'):cases.append((e['round'],e['group'],P/'live'/pathlib.Path(e['manifest']).parent.name))
def percentile(v,q):
 v=sorted(v);x=(len(v)-1)*q;i=int(x);return v[i]+(v[min(i+1,len(v)-1)]-v[i])*(x-i)
def describe(v):return {'median':statistics.median(v),'iqr':percentile(v,.75)-percentile(v,.25),'q1':percentile(v,.25),'q3':percentile(v,.75)}
raw=[];workers=[]
for no,group,p in cases:
 d=json.loads((p/'manifest.json').read_text());
 if not d['groups']:continue
 g=d['groups'][0];rs=g['dispatch_records'];elapsed=g['elapsed_seconds'];before=g['parent_snapshot_before'];after=g['parent_snapshot_after']; outcome=[];lats=[];prep=[];storage=[]
 for r in rs:
  wid=r['worker'];base=p/(d['arm']+'-'+d['cache_mode'])/wid;success=r.get('exit_code')==0 and r.get('ctest_passed') is True;oom=r.get('oom_verified') is True
  kind='success' if success else 'oom' if oom and str(r.get('error','')).startswith("RuntimeError('build failed rc=") else 'infrastructure_error';outcome.append(kind)
  latency=r.get('finished_unix',0)-r.get('queued_at_unix',0);lats.append(latency);prep.append(r.get('cache_prep_seconds'));storage.append(r.get('cache_copy_bytes',0) if d['cache_mode']=='private_warm' else 0)
  f=base/'metrics/build-ccache-log-stats.txt';hits=miss=den='N/A'
  if f.exists():
   text=f.read_text();m=re.search(r'Hits:\s*(\d+)\s*/\s*(\d+)',text);n=re.search(r'Misses:\s*(\d+)\s*/\s*(\d+)',text)
   if not m or not n or m[2]!=n[2] or int(m[1])+int(n[1])!=int(m[2]):raise ValueError(str(f))
   hits,miss,den=int(m[1]),int(n[1]),int(m[2])
  workers.append(dict(group=group,round=no,worker=wid,outcome=kind,exit_code=r.get('exit_code','N/A'),queue_seconds=r.get('queue_seconds','N/A'),end_to_end_seconds=latency,cache_prep_seconds=r.get('cache_prep_seconds','N/A'),private_copy_logical_bytes=storage[-1],cache_hits=hits,cache_misses=miss,cacheable_calls=den))
 success=outcome.count('success');pressure0=before.get('memory_pressure',{});pressure1=after.get('memory_pressure',{})
 def pressure(kind):
  a=pressure0.get(kind,{}).get('total');b=pressure1.get(kind,{}).get('total');return (b-a)/1e6 if isinstance(a,(int,float)) and isinstance(b,(int,float)) else 'N/A'
 samples=g.get('parent_samples',[]);raw.append(dict(group=group,round=no,manifest=str((p/'manifest.json').relative_to(R.parent)),valid=g.get('protocol_valid',False),classification='infra_failure' if 'infrastructure_error' in outcome or not g.get('protocol_valid') else 'oom' if 'oom' in outcome else 'success',success_workers=success,oom_workers=outcome.count('oom'),makespan_s=elapsed,successful_throughput_s=success/elapsed,max_concurrency=g.get('max_concurrency','N/A'),max_reserved_mb=g.get('max_reserved_mb','N/A'),parent_memory_peak_bytes=after.get('memory_peak_bytes','N/A'),parent_cpu_seconds=(after['cpu_stat']['usage_usec']-before['cpu_stat']['usage_usec'])/1e6,parent_throttled_seconds=(after['cpu_stat']['throttled_usec']-before['cpu_stat']['throttled_usec'])/1e6,parent_oom=after['memory_events']['oom']-before['memory_events']['oom'],parent_oom_kill=after['memory_events']['oom_kill']-before['memory_events']['oom_kill'],memory_psi_some_seconds=pressure('some'),memory_psi_full_seconds=pressure('full'),task_latency_p50_s=percentile(lats,.5),task_latency_p95_s=percentile(lats,.95),cache_prep_total_worker_seconds=sum(x for x in prep if isinstance(x,(int,float))),private_copy_logical_bytes=sum(x for x in storage if isinstance(x,(int,float))),cache_workers_measured=sum(w['cache_hits']!='N/A' for w in workers[-len(rs):]),samples=len(samples)))
def write(name,rows):
 if rows:
  with (P/name).open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
write('raw_results.csv',raw);write('workers.csv',workers)
summary=[]
for group in ('G0','G1','G2','G3'):
 items=[r for r in raw if r['group']==group and r['valid'] and r['classification']!='infra_failure'];out={'group':group,'valid_batches':len(items),'worker_success_rate':sum(r['success_workers'] for r in items)/(4*len(items)) if items else 'N/A','oom_workers':sum(r['oom_workers'] for r in items),'oom_batches':sum(r['oom_workers']>0 for r in items)}
 for metric in ('makespan_s','successful_throughput_s','parent_memory_peak_bytes','parent_cpu_seconds','parent_throttled_seconds','memory_psi_some_seconds','memory_psi_full_seconds','task_latency_p50_s','task_latency_p95_s','cache_prep_total_worker_seconds','private_copy_logical_bytes'):
  vals=[r[metric] for r in items if isinstance(r[metric],(int,float))];s=describe(vals) if vals else {};out[metric+'_median']=s.get('median','N/A');out[metric+'_iqr']=s.get('iqr','N/A')
 summary.append(out)
write('summary.csv',summary);write('comparison.csv',summary);print('status',status['state'],'batch counts',{x['group']:x['valid_batches'] for x in summary},'raw',len(raw),'workers',len(workers))
