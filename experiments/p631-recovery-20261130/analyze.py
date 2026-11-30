import pathlib,json,csv,re,collections
p=pathlib.Path(__file__).resolve().parent; rows=[];workers=[]
for f in (p/'live').glob('*/manifest.json'):
 d=json.loads(f.read_text());r=d['rows'];strategy=d['strategy'];kind='calibration' if len(r)==1 else strategy;success=sum(x['exit_code']==0 for x in r);oom=sum(bool(x.get('oom_verified')) for x in r);assert not d.get('error') and d['parent_removed'] and d['seed_before']==d['seed_after'] and d['parent_cpu_max']=='400000 100000'
 events=[]
 for x in r:
  assert x['limit_verification']['verified'] and x['container_absent'] and x['workspace_removed'] and x['cache_probe_rc']==0
  if x['exit_code']:
   assert x['oom_verified'] and x['cgroup_final_snapshot']['memory_events']['oom_kill']>x['cgroup_initial_snapshot']['memory_events']['oom_kill'] and json.loads(x['docker_state_evidence']['stdout'])['OOMKilled']
  events += [(x['launch_started_unix'],1),(x['finished_unix'],-1)];ph=x.get('phases',[]);peak=ph[0]['cgroup_after']['memory_peak_bytes'] if ph else x.get('cgroup_final_snapshot',{}).get('memory_peak_bytes','N/A');stats=f.parent/strategy/x['worker']/'metrics/build-ccache-log-stats.txt';hits=miss='N/A'
  if stats.exists():
   text=stats.read_text();h=re.search(r'Hits:\s*(\d+)\s*/\s*(\d+)',text);m=re.search(r'Misses:\s*(\d+)\s*/\s*(\d+)',text);assert h and m and h[2]==m[2] and int(h[1])+int(m[1])==int(h[2]);hits=int(h[1]);miss=int(m[1])
  workers.append(dict(batch=kind,worker=x['worker'],status='success' if x['exit_code']==0 else 'oom',reservation_mib=x.get('reservation_mb','N/A'),actual_cumulative_peak_bytes=peak,prediction_error_mib=576-peak/1024**2 if isinstance(peak,int) else 'N/A',queue_s=x['queue_seconds'],hits=hits,misses=miss))
 events.sort(key=lambda x:(x[0],x[1]));active=maxc=0
 for _,v in events:active+=v;maxc=max(maxc,active)
 ds=d['decisions'];cnt=collections.Counter((x['action'],x['reason']) for x in ds);sam=d['samples'];before=d['parent_before'];after=d['parent_after'];rows.append(dict(batch=kind,success=f'{success}/{len(r)}',oom_workers=oom,parent_oom_kill=after['memory_events']['oom_kill']-before['memory_events']['oom_kill'],makespan_s=d['elapsed_seconds'],max_worker_interval_concurrency=maxc,parent_peak_bytes=after['memory_peak_bytes'],sampled_parent_current_peak_bytes=max(x['snapshot']['memory_current_bytes'] for x in sam),pressure_waits=sum(n for (a,b),n in cnt.items() if a=='wait' and b in ('high_current_or_psi_or_new_oom','hysteresis_hold')),budget_waits=cnt.get(('wait','reservation_budget_fifo'),0),seed_unchanged=True,manifest=str(f.relative_to(p))))
for name,rs in [('comparison.csv',rows),('raw_results.csv',workers)]:
 with (p/name).open('w',newline='') as h:w=csv.DictWriter(h,fieldnames=rs[0]);w.writeheader();w.writerows(rs)
print(json.dumps(rows,indent=2));print('worker results',json.dumps(workers,indent=2))
