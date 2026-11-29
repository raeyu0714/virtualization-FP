import pathlib,json,subprocess,time,sys,hashlib
root=pathlib.Path('/workspace/projects/agent-resource-sandbox');stage=root/'experiments/p62-generalization-stage-20261130';live=root/'experiments/p62-generalization-live-20261130';out=root/'experiments/p62-generalization-control-20261130';out.mkdir(parents=True,exist_ok=True)
expected={'scripts/adaptive_admission.py':'940b15b20d5e25620948c46e69ac9622777fcc2c832c6744f37843e40a9ec0bb','scripts/docker_resource_policy.py':'6d6f04b5ad283320acc6f5143516c8c3aca196077c92553674fea180ac8acd0d','scripts/p43_workload_adapter_20261129.py':'26f91df5154a7b235cfce98975056691c242e0420c8ba04f310b043f9f9aba83','scripts/cgroup_metrics.py':'d3e29fab6735d02f02c5157f71a8bfca499d124c5fc1782015a25ec2509e8647','reservation_profile.json':'4a3e28b5a4fc331e1b0ade1a8f5aed5077717b24f389b9de15ea0023b95654f3'}
status={'state':'running','batches':[],'start_unix':time.time(),'cutoff_unix':1795984970}
def save():
 t=out/'status.tmp';t.write_text(json.dumps(status,indent=2)+'\n');t.replace(out/'status.json')
def fail(reason):status.update(state='stopped',reason=reason);save();sys.exit(1)
for path,h in expected.items():
 if hashlib.sha256((stage/path).read_bytes()).hexdigest()!=h:fail('frozen dependency mismatch '+path)
for workload in ('W1','W2','W3'):
 for strategy in ('R1','R3','R4'):
  if time.time()+300>status['cutoff_unix']:fail('treatment cutoff reached')
  prior=set(live.glob('*/manifest.json')) if live.exists() else set();tag=workload+'-'+strategy;cmd=['timeout','--signal=TERM','--kill-after=5s','295s',sys.executable,str(stage/'scripts/p61_runner.py'),'--strategy',strategy,'--workload',workload];entry={'strategy':strategy,'workload':workload,'command':cmd};status['batches'].append(entry);save()
  with (out/(tag+'.stdout')).open('wb') as stdout,(out/(tag+'.stderr')).open('wb') as stderr:r=subprocess.run(cmd,cwd=root,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr)
  entry['rc']=r.returncode;new=set(live.glob('*/manifest.json'))-prior
  if len(new)!=1:save();fail(tag+' missing or ambiguous manifest')
  f=new.pop();entry['manifest']=str(f);save()
  try:
   d=json.loads(f.read_text());assert r.returncode==0 and d['strategy']==strategy and d['workload']==workload and d['sequence']=={'W1':'AAAA','W2':'BBBB','W3':'ABAB'}[workload] and not d.get('error') and d['parent_removed'] and d['seed_before']==d['seed_after'] and d['parent_cpu_max']=='400000 100000' and len(d['rows'])==4 and d['elapsed_seconds']<=300
   for x in d['rows']:
    assert x['limit_verification']['verified'] and x['container_absent'] and x['workspace_removed'] and x['cache_probe_rc']==0
    if x['exit_code']!=0:
     assert x['oom_verified'] and str(x.get('error','')).startswith("RuntimeError('build failed rc=") and x['cgroup_final_snapshot']['memory_events']['oom_kill']>x['cgroup_initial_snapshot']['memory_events']['oom_kill'] and json.loads(x['docker_state_evidence']['stdout'])['OOMKilled']
    else:assert x['ctest_passed']
    for log in (f.parent/strategy/x['worker']/'logs').glob('*.log'):assert 'permission denied' not in log.read_text(errors='replace').lower()
   for sample in d['samples']:
    snap=sample['snapshot'];assert all(isinstance(snap.get(k),int) for k in ('memory_current_bytes','memory_peak_bytes')) and snap['memory_pressure']['some'] and 'oom_kill' in snap['memory_events']
   names=subprocess.run(['sudo','-n','docker','ps','-a','--format','{{.Names}}'],capture_output=True,text=True,check=True,timeout=15).stdout.splitlines();assert not any(n.startswith('arsb-p43-') for n in names)
   entry.update(valid=True,oom=sum(bool(x.get('oom_verified')) for x in d['rows']),duration=d['elapsed_seconds'])
  except Exception as e:entry['error']=repr(e);save();fail(tag+' infrastructure or audit failure '+repr(e))
  save()
status['state']='complete';status['finished_unix']=time.time();save()
