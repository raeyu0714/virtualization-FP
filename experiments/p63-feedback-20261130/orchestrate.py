import pathlib,json,subprocess,time,sys,hashlib
root=pathlib.Path('/workspace/projects/agent-resource-sandbox');stage=root/'experiments/p63-feedback-stage-20261130';live=root/'experiments/p63-feedback-live-20261130';out=root/'experiments/p63-feedback-control-20261130';out.mkdir(parents=True,exist_ok=True)
expected={'scripts/adaptive_admission.py':'940b15b20d5e25620948c46e69ac9622777fcc2c832c6744f37843e40a9ec0bb','scripts/docker_resource_policy.py':'6d6f04b5ad283320acc6f5143516c8c3aca196077c92553674fea180ac8acd0d','scripts/p43_workload_adapter_20261129.py':'26f91df5154a7b235cfce98975056691c242e0420c8ba04f310b043f9f9aba83','scripts/cgroup_metrics.py':'d3e29fab6735d02f02c5157f71a8bfca499d124c5fc1782015a25ec2509e8647','reservation_profile.json':'4a3e28b5a4fc331e1b0ade1a8f5aed5077717b24f389b9de15ea0023b95654f3','patches/real-c-ff29a9.patch':'0a2a0dfb22117d747c8b688f2ad37a6c6f75b89aab31d9f8c9f6ca95af373038','patches/A-localized-cpp.patch':'fb91cac21e13108c5e11a51b4ad01ee2a175c8f179e1b7fca6e1159394e4ab18'}
s={'state':'running','batches':[],'start_unix':time.time(),'cutoff_unix':1796005852}
def save():
 t=out/'status.tmp';t.write_text(json.dumps(s,indent=2)+'\n');t.replace(out/'status.json')
def fail(reason):s.update(state='stopped',reason=reason);save();sys.exit(1)
for path,h in expected.items():
 if hashlib.sha256((stage/path).read_bytes()).hexdigest()!=h:fail('hash mismatch '+path)
for workload in ('W1','W2'):
 for strategy in ('R1','R4a','R4b'):
  if time.time()+300>s['cutoff_unix']:fail('treatment cutoff')
  old=set(live.glob('*/manifest.json')) if live.exists() else set();tag=workload+'-'+strategy;cmd=['timeout','--signal=TERM','--kill-after=5s','295s',sys.executable,str(stage/'scripts/p61_runner.py'),'--strategy',strategy,'--workload',workload];e={'workload':workload,'strategy':strategy,'command':cmd};s['batches'].append(e);save()
  with (out/(tag+'.stdout')).open('wb') as stdout,(out/(tag+'.stderr')).open('wb') as stderr:r=subprocess.run(cmd,cwd=root,stdout=stdout,stderr=stderr,stdin=subprocess.DEVNULL)
  e['rc']=r.returncode;new=set(live.glob('*/manifest.json'))-old
  if len(new)!=1:save();fail(tag+' missing/ambiguous manifest')
  f=new.pop();e['manifest']=str(f);save()
  try:
   d=json.loads(f.read_text());assert r.returncode==0 and not d.get('error') and d['strategy']==strategy and d['workload']==workload and d['parent_removed'] and d['seed_before']==d['seed_after'] and d['parent_cpu_max']=='400000 100000' and len(d['rows'])==4 and d['elapsed_seconds']<=300
   for x in d['rows']:
    assert x['limit_verification']['verified'] and x['container_absent'] and x['workspace_removed'] and x['cache_probe_rc']==0
    if x['exit_code']!=0:assert x['oom_verified'] and str(x.get('error','')).startswith("RuntimeError('build failed rc=") and x['cgroup_final_snapshot']['memory_events']['oom_kill']>x['cgroup_initial_snapshot']['memory_events']['oom_kill'] and json.loads(x['docker_state_evidence']['stdout'])['OOMKilled']
    else:assert x['ctest_passed']
    for log in (f.parent/strategy/x['worker']/'logs').glob('*.log'):assert 'permission denied' not in log.read_text(errors='replace').lower()
   assert d['samples'] and all(isinstance(v.get('snapshot',{}).get('memory_current_bytes'),int) for v in d['samples'])
   e.update(valid=True,oom=sum(bool(x.get('oom_verified')) for x in d['rows']),duration=d['elapsed_seconds'])
  except Exception as err:e['error']=repr(err);save();fail(tag+' invalid '+repr(err))
  save()
s.update(state='complete',finished_unix=time.time());save()
