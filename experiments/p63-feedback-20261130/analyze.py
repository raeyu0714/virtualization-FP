import pathlib,json,csv,re,collections
P=pathlib.Path(__file__).resolve().parent;root=P/'live';status=json.loads((P/'control/status.json').read_text());rows=[];workers=[]
for ent in status['batches']:
 if not ent.get('manifest'):continue
 f=root/pathlib.PurePosixPath(ent['manifest']).parent.name/'manifest.json'
 if not f.exists():continue
 d=json.loads(f.read_text());w=d['workload'];s=d['strategy'];rs=d.get('rows',[])
 if len(rs)!=4:continue
 points=[];success=0;oom=0
 for r in rs:
  points.extend([(r['launch_started_unix'],1),(r['finished_unix'],-1)]);ok=r.get('exit_code')==0;success+=ok;oom+=bool(r.get('oom_verified'));ph=r.get('phases',[]);peak=ph[0]['cgroup_after']['memory_peak_bytes'] if ph else r.get('cgroup_final_snapshot',{}).get('memory_peak_bytes','N/A');res=r.get('reservation_mb','N/A');pred=d['profile']['roles'].get(r['patch'],{'reservation_mb':d['profile']['unknown_mb']})['reservation_mb'];error=pred-peak/(1024**2) if isinstance(peak,(int,float)) else 'N/A';log=f.parent/s/r['worker']/'metrics/build-ccache-log-stats.txt';hit=miss='N/A'
  if log.exists():
   text=log.read_text();h=re.search(r'Hits:\s*(\d+)\s*/\s*(\d+)',text);m=re.search(r'Misses:\s*(\d+)\s*/\s*(\d+)',text);assert h and m and h[2]==m[2] and int(h[1])+int(m[1])==int(h[2]);hit=int(h[1]);miss=int(m[1])
  workers.append(dict(workload=w,strategy=s,worker=r['worker'],patch=r['patch'],status='success' if ok else 'oom' if r.get('oom_verified') else 'infra_error',queue_seconds=r['queue_seconds'],latency_seconds=r['finished_unix']-r['queued_at_unix'],actual_cgroup_peak_bytes=peak,adaptive_profile_prediction_mb=pred,prediction_minus_actual_mib=error,assigned_reservation_mb=res,cache_hits=hit,cache_misses=miss))
 points.sort(key=lambda x:(x[0],x[1]));active=peakc=0
 for _,v in points:active+=v;peakc=max(peakc,active)
 before=d['parent_before'];after=d['parent_after'];duration=d['elapsed_seconds'];avg=sum(r['finished_unix']-r['launch_started_unix'] for r in rs)/duration;decision=collections.Counter(x['action']+':'+x['reason'] for x in d.get('decisions',[]));rows.append(dict(workload=w,strategy=s,valid=bool(ent.get('valid')),success=f'{success}/4',oom=oom,makespan_s=duration,throughput_success_s=success/duration,max_worker_interval_concurrency=peakc,mean_worker_interval_concurrency=avg,parent_peak_bytes=after['memory_peak_bytes'],parent_cpu_s=(after['cpu_stat']['usage_usec']-before['cpu_stat']['usage_usec'])/1e6,parent_throttled_s=(after['cpu_stat']['throttled_usec']-before['cpu_stat']['throttled_usec'])/1e6,psi_some_s=(after['memory_pressure']['some']['total']-before['memory_pressure']['some']['total'])/1e6,psi_full_s=(after['memory_pressure']['full']['total']-before['memory_pressure']['full']['total'])/1e6,decision_counts=json.dumps(decision,sort_keys=True),seed_unchanged=d['seed_before']==d['seed_after'],parent_removed=d['parent_removed'],manifest=str(f.relative_to(P))))
rows.sort(key=lambda x:(x['workload'],x['strategy']));workers.sort(key=lambda x:(x['workload'],x['strategy'],x['worker']))
for name,data in [('comparison.csv',rows),('raw_results.csv',workers)]:
 if data:
  with (P/name).open('w',newline='') as f:c=csv.DictWriter(f,fieldnames=data[0]);c.writeheader();c.writerows(data)
print('state',status['state'],'batches',len(rows),'workers',len(workers));print(json.dumps(rows,indent=2))
