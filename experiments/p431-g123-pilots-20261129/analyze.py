import json,csv,pathlib,re,statistics
P=pathlib.Path(__file__).resolve().parent; root=P.parent
cases={'G0':root/'p431-final-g0-20261129/live/20261129T225714-f77152c8','G1':P/'live/20261129T231158-747cc5be','G2':P/'live/20261129T231543-ab52b5ae','G3':P/'live/20261129T231729-67e956a7'}
rows=[]
for group,p in cases.items():
 d=json.loads((p/'manifest.json').read_text()); g=d['groups'][0]; workers=g['dispatch_records']; events=[];den=hits=miss=0; nstats=0; logs_bad=[]
 for r in workers:
  events.extend([(r['launch_started_unix'],1,r['reservation_mb']),(r['finished_unix'],-1,r['reservation_mb'])]);base=p/(d['arm']+'-'+d['cache_mode'])/r['worker']; stats=base/'metrics/build-ccache-log-stats.txt'
  if stats.exists():
   text=stats.read_text();m=re.search(r'Hits:\s*(\d+)\s*/\s*(\d+)',text);n=re.search(r'Misses:\s*(\d+)\s*/\s*(\d+)',text)
   if not m or not n or m[2]!=n[2] or int(m[1])+int(n[1])!=int(m[2]): raise ValueError(str(stats))
   hits+=int(m[1]);miss+=int(n[1]);den+=int(m[2]);nstats+=1
  for f in (base/'logs').glob('*.log'):
   if 'permission denied' in f.read_text(errors='replace').lower():logs_bad.append(str(f))
 active=reserved=peak=peakres=0
 for _,v,n in sorted(events,key=lambda t:(t[0],t[1])):
  active+=v;reserved+=v*n;peak=max(peak,active);peakres=max(peakres,reserved);assert active>=0 and reserved>=0
 assert active==reserved==0 and peak==g['max_concurrency']
 assert all(r.get('cache_probe_rc')==0 and r.get('limit_verification',{}).get('verified') and r.get('container_absent') and r.get('workspace_removed') for r in workers)
 assert d['parent_removed'] and d['seed_sha256_before']==d['seed_sha256_after'] and g['parent_cpu_max']=='400000 100000' and not logs_bad and len(workers)==4 and g['protocol_valid']
 if d['arm']=='memory_admission': assert peakres<=2432
 success=sum(r.get('exit_code')==0 and r.get('ctest_passed') is True for r in workers);oom=sum(r.get('oom_verified') is True for r in workers)
 for r in workers:
  if r.get('oom_verified'):
   before=r['cgroup_initial_snapshot']['memory_events']['oom_kill'];after=r['cgroup_final_snapshot']['memory_events']['oom_kill'];assert after>before
 before=g['parent_snapshot_before'];after=g['parent_snapshot_after'];samples=g['parent_samples'];intervals=[b['monotonic']-a['monotonic'] for a,b in zip(samples,samples[1:])]
 rows.append(dict(group=group,arm=d['arm'],cache_mode=d['cache_mode'],valid=g['protocol_valid'],worker_success=f'{success}/4',oom_workers=oom,makespan_s=round(g['elapsed_seconds'],3),successful_throughput_per_s=round(success/g['elapsed_seconds'],5),max_worker_interval_concurrency=peak,max_interval_reservation_mb=peakres,queue_s=';'.join(str(round(r['queue_seconds'],3)) for r in workers),parent_memory_peak_bytes=after['memory_peak_bytes'],parent_cpu_usage_s=round((after['cpu_stat']['usage_usec']-before['cpu_stat']['usage_usec'])/1e6,3),parent_throttled_s=round((after['cpu_stat']['throttled_usec']-before['cpu_stat']['throttled_usec'])/1e6,3),parent_oom=after['memory_events']['oom']-before['memory_events']['oom'],parent_oom_kill=after['memory_events']['oom_kill']-before['memory_events']['oom_kill'],cache_hits=hits if nstats else 'N/A',cache_misses=miss if nstats else 'N/A',cacheable_calls=den if nstats else 'N/A',workers_with_cache_stats=nstats,samples=len(samples),median_sample_interval_s=round(statistics.median(intervals),3),seed_unchanged=True,cleanup=True,manifest=str((p/'manifest.json').relative_to(root.parent))))
with (P/'comparison.csv').open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
for r in rows:print(r)
