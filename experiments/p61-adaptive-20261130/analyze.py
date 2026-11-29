import pathlib,json,csv,re,collections
p=pathlib.Path(__file__).resolve().parent;root=p/'p61-adaptive-live-20261130';rows=[];worker=[]
for f in root.glob('*/manifest.json'):
 d=json.loads(f.read_text());s=d['strategy'];rs=d['rows'];assert len(rs)==4 and not d.get('error') and d['seed_before']==d['seed_after'] and d['parent_removed'] and d['parent_cpu_max']=='400000 100000'
 points=[]
 for r in rs:
  assert r['limit_verification']['verified'] and r['cache_probe_rc']==0 and r['container_absent'] and r['workspace_removed']
  points.extend([(r['launch_started_unix'],1),(r['finished_unix'],-1)]);ok=r['exit_code']==0
  if not ok:assert r['oom_verified'] and r['cgroup_final_snapshot']['memory_events']['oom_kill']>r['cgroup_initial_snapshot']['memory_events']['oom_kill'] and json.loads(r['docker_state_evidence']['stdout'])['OOMKilled']
  phases=r.get('phases',[]);peak=phases[0]['cgroup_after']['memory_peak_bytes'] if phases else r.get('cgroup_final_snapshot',{}).get('memory_peak_bytes','N/A');log=f.parent/s/r['worker']/'metrics/build-ccache-log-stats.txt';hits=miss='N/A'
  if log.exists():
   txt=log.read_text();h=re.search(r'Hits:\s*(\d+)\s*/\s*(\d+)',txt);m=re.search(r'Misses:\s*(\d+)\s*/\s*(\d+)',txt);assert h and m and h[2]==m[2] and int(h[1])+int(m[1])==int(h[2]);hits=int(h[1]);miss=int(m[1])
  worker.append(dict(strategy=s,worker=r['worker'],status='success' if ok else 'oom',reservation_mb=r.get('reservation_mb'),actual_cgroup_peak_bytes=peak,queue_seconds=r['queue_seconds'],latency_seconds=r['finished_unix']-r['queued_at_unix'],cache_hits=hits,cache_misses=miss))
 points.sort(key=lambda x:(x[0],x[1]));active=peak=0
 for _,n in points:active+=n;peak=max(peak,active)
 assert peak<=d['resources']['concurrency'];duration=d['elapsed_seconds'];avg=sum(r['finished_unix']-r['launch_started_unix'] for r in rs)/duration;before=d['parent_before'];after=d['parent_after'];success=sum(r['exit_code']==0 for r in rs)
 def psi(k):return (after['memory_pressure'][k]['total']-before['memory_pressure'][k]['total'])/1e6
 rows.append(dict(strategy=s,success=f'{success}/4',oom=sum(bool(r.get('oom_verified')) for r in rs),makespan_seconds=duration,successful_throughput=success/duration,peak_worker_interval_concurrency=peak,avg_worker_interval_concurrency=avg,parent_peak_bytes=after['memory_peak_bytes'],parent_cpu_seconds=(after['cpu_stat']['usage_usec']-before['cpu_stat']['usage_usec'])/1e6,parent_throttled_seconds=(after['cpu_stat']['throttled_usec']-before['cpu_stat']['throttled_usec'])/1e6,psi_some_seconds=psi('some'),psi_full_seconds=psi('full'),seed_unchanged=True,cleanup=True,manifest=str(f.relative_to(p))))
rows.sort(key=lambda r:r['strategy']);worker.sort(key=lambda r:(r['strategy'],r['worker']));assert [r['strategy'] for r in rows]==['R0','R1','R2','R3','R4'] and len(worker)==20
for name,data in [('comparison.csv',rows),('raw_results.csv',worker)]:
 with (p/name).open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=data[0].keys());w.writeheader();w.writerows(data)
r4=next(root.glob('*/R4/*/result.json'),None)
print(json.dumps(rows,indent=2))
