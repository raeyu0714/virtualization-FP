#!/usr/bin/env python3
import hashlib,json,os,pathlib,re,shutil,signal,subprocess,sys,time,uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]; OUT=ROOT/'experiments/p4-patchb-permissions-20261129'; BASE=ROOT/'tools/third_party/ccache'; SEED=ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache'; IMAGE='sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff'; REV='14cda36b68ca5df18f78837e2f0a771009bdbb53'; HARD=time.mktime(time.strptime('2026-11-29 18:17:15','%Y-%m-%d %H:%M:%S')); RESERVE=8*1024**3
sys.path.insert(0,str(ROOT/'scripts')); import docker_resource_policy as policy
CG=policy._CGROUP; ACTIVE=None; PARENT=None; CLEAN=None
PATCHES=[('A-localized-cpp','bf6117c973d0319c7b41b5a4d88ade215fa3a10f','reverse'),('B-shared-header','13224f01c674c737a3e418cf8e1a2b194085dc7d','reverse')]
FLAGS='-G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DCCACHE_DEV_MODE=OFF -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache'
def run(a,timeout=20): return subprocess.run(a,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
def dump(p,x): p.write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def treehash(root):
 h=hashlib.sha256()
 for p in sorted(root.rglob('*')):
  h.update(p.relative_to(root).as_posix().encode()+b'\0')
  if p.is_file():
   h.update(b'F'+str(p.stat().st_size).encode()+b'\0')
   with p.open('rb') as f:
    for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
  elif p.is_dir(): h.update(b'D')
  elif p.is_symlink(): h.update(b'L'+os.readlink(p).encode())
 return h.hexdigest()
def cleanup(reason):
 global ACTIVE,PARENT
 rec={'reason':reason,'at':time.time(),'container':ACTIVE,'parent':PARENT,'before':{},'after':{}}
 if ACTIVE:
  rec['before']['inspect']=run(['sudo','-n','docker','inspect','--format','{{.State.Status}}',ACTIVE],5).stdout.strip()
  run(['sudo','-n','docker','kill',ACTIVE],5); run(['sudo','-n','docker','rm','-f',ACTIVE],10)
  rec['after']['inspect']=run(['sudo','-n','docker','inspect','--format','{{.State.Status}}',ACTIVE],5).stderr.strip() or 'absent'; ACTIVE=None
 if PARENT:
  try: policy.remove_parent_envelope(PARENT); rec['after']['parent']='removed'
  except Exception as e: rec['after']['parent_error']=repr(e)
  PARENT=None
 if CLEAN:
  with CLEAN.open('a') as f:f.write(json.dumps(rec)+'\n')
def sig(n,f): cleanup('signal '+str(n)); raise SystemExit(128+n)
signal.signal(signal.SIGTERM,sig); signal.signal(signal.SIGINT,sig)
def memavail():
 for l in pathlib.Path('/proc/meminfo').read_text().splitlines():
  if l.startswith('MemAvailable:'): return int(l.split()[1])*1024
def live(name,parent):
 a=memavail()
 if a is None or a<RESERVE: raise RuntimeError('host reserve violation '+str(a))
 v=policy._verify_container_limits(name,parent,4096,cpus='400000 100000',pids='512')
 cg=policy._container_cgroup(name)
 if not v.get('verified') or cg is None or parent not in cg.parents: raise RuntimeError('live cgroup isolation/ancestry mismatch '+repr(v))
 return v,cg,a
def execphase(name,argv,log,deadline,parent):
 t=time.monotonic(); peak=0; series=[]; p=subprocess.Popen(['sudo','-n','docker','exec',name,*argv],stdout=log.open('wb'),stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
 while p.poll() is None:
  if time.monotonic()>deadline or time.time()>=HARD: run(['sudo','-n','docker','kill',name]); p.wait(timeout=8); break
  v,cg,a=live(name,parent); snap=CG.snapshot(cg); peak=max(peak,snap.get('memory_current_bytes') or 0); series.append({'t_seconds':time.monotonic()-t,'memory_current_bytes':snap.get('memory_current_bytes'),'cpu_usage_usec':snap.get('cpu_stat',{}).get('usage_usec'),'io_stat':snap.get('io_stat',{}),'memavailable_bytes':a}); time.sleep(.5)
 return {'rc':p.returncode if p.poll() is not None else 124,'elapsed_s':time.monotonic()-t,'sampled_memory_current_peak_bytes':peak,'memory_peak_kind':'sampled memory.current; not kernel peak','sample_count':len(series),'series':series}
def main():
 global ACTIVE,PARENT,CLEAN
 OUT.mkdir(parents=True,exist_ok=True); CLEAN=OUT/'cleanup.jsonl'; (OUT/'runner-snapshot.py').write_text(pathlib.Path(__file__).read_text());
 if run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}}']).stdout.strip()!=IMAGE: raise RuntimeError('pinned image absent/mismatch')
 if run(['git','-C',str(BASE),'rev-parse','HEAD']).stdout.strip()!=REV: raise RuntimeError('baseline mismatch')
 if memavail()<RESERVE: raise RuntimeError('host reserve below 8GiB')
 PARENT=policy.create_parent_envelope('p4pilot-'+uuid.uuid4().hex[:8],4096,8,64); props=dict(x.split('=',1) for x in PARENT['properties'].splitlines() if '=' in x); parent=(pathlib.Path('/sys/fs/cgroup')/props['ControlGroup'].lstrip('/')).resolve(strict=True)
 if CG.snapshot(parent).get('memory_swap_max_bytes')!=0: raise RuntimeError('parent swap limit mismatch')
 manifest={'baseline':REV,'image':IMAGE,'seed':str(SEED),'seed_sha256_initial':treehash(SEED),'groups':[],'parent_cgroup':str(parent)}; overall=time.monotonic()+max(0,HARD-time.time()-5)
 try:
  for patch,commit,direction in PATCHES[1:]:
   patchfile=ROOT/'experiments/p4-partial-cache-pilots-20261129/B-shared-header.patch';
   for mode in ('shared-readonly',):
    if time.time()>=HARD: raise RuntimeError('absolute stop reached')
    start=time.time(); mono=time.monotonic(); deadline=min(mono+150,overall); tag=f'{patch}-{mode}'; rd=OUT/f'{tag}-{time.strftime("%Y%m%dT%H%M%S")}-{uuid.uuid4().hex[:4]}'; rd.mkdir(); source=rd/'src'; source.mkdir();
    tar=subprocess.Popen(['git','-C',str(BASE),'archive',REV],stdout=subprocess.PIPE); subprocess.run(['tar','-x','-C',str(source)],stdin=tar.stdout,check=True); tar.wait()
    apply_args=['git','-C',str(source),'apply']+(['--reverse','--check'] if direction=='reverse' else ['--check'])+[str(patchfile)]
    chk=subprocess.run(apply_args,capture_output=True,text=True)
    if chk.returncode: raise RuntimeError(f'{tag} patch apply failed {chk.stderr}')
    applied=subprocess.run(['git','-C',str(source),'apply']+(['--reverse'] if direction=='reverse' else [])+[str(patchfile)],capture_output=True,text=True)
    if applied.returncode: raise RuntimeError(f'{tag} patch apply failed {applied.stderr}')
    (rd/'patch-apply-check.txt').write_text(json.dumps({'check_argv':apply_args,'check_rc':chk.returncode,'check_stderr':chk.stderr,'apply_argv':applied.args,'apply_rc':applied.returncode,'apply_stderr':applied.stderr},indent=2)+'\\n')
    # Save exact applied source patch and source digest.
    (rd/'patch.diff').write_bytes(patchfile.read_bytes())
    changed=subprocess.check_output(['git','-C',str(BASE),'diff-tree','--no-commit-id','--name-only','-r',commit],text=True).splitlines()
    preserved=rd/'patched-source-files'; preserved.mkdir()
    for rel in changed:
     srcfile=source/rel
     if srcfile.is_file():
      target=preserved/rel; target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(srcfile,target)
    cache=rd/'cache'
    prep0=time.monotonic()
    if mode=='warm':
     shutil.copytree(SEED,cache,copy_function=shutil.copy2)
     for d in (p for p in cache.rglob('*') if p.is_dir()):d.chmod(0o777)
     for f in (p for p in cache.rglob('*') if p.is_file()):f.chmod(0o666)
     cache.chmod(0o777); mountcache=cache
    else: mountcache=SEED
    prep=time.monotonic()-prep0; before=treehash(mountcache); work=rd/'work'; work.mkdir(); work.chmod(0o777); name='p4pilot-'+uuid.uuid4().hex[:8]; ACTIVE=name
    env=['--env','MODE='+mode,'--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1','--env','CCACHE_TEMPDIR=/tmp','--env','CCACHE_STATSLOG=/work/ccache-stats.log']
    if mode=='shared-readonly':env+=['--env','CCACHE_READONLY=true']
    cmd=['sudo','-n','docker','run','-d','--pull=never','--name',name,'--network=none','--cpus=4','--memory=4g','--memory-swap=4g','--pids-limit=512','--cgroup-parent',PARENT['unit'],'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777','--mount',f'type=bind,src={source},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work','--mount',f'type=bind,src={mountcache},dst=/cache'+(',readonly' if mode=='shared-readonly' else ''),*env,IMAGE,'sh','-ceu','sleep 200']
    cr=run(cmd,15)
    if cr.returncode: raise RuntimeError('container start failed '+cr.stderr)
    row={'patch':patch,'commit':commit,'direction':direction,'mode':mode,'path':str(rd),'source_revision':REV,'source_patched_files':[str(p.relative_to(source)) for p in source.rglob('*') if p.is_file() and p.relative_to(source).as_posix() in changed],'container':name,'round_start_unix':start,'cache_prep_seconds':prep,'cache_prep_bytes':sum(p.stat().st_size for p in cache.rglob('*') if p.is_file()) if mode=='warm' else 0,'cache_before_sha256':before,'patch_apply_check_rc':chk.returncode,'patch_apply_stderr':chk.stderr,'commands':{'build':f'cmake -S /src -B /work/build {FLAGS} && cmake --build /work/build --parallel 4','test':'ctest --test-dir /work/build --output-on-failure'}}; manifest['groups'].append(row); dump(OUT/'manifest.json',manifest)
    try:
     v,cg,a=live(name,parent); row['limits_verified']=v; row['docker_inspect']=run(['sudo','-n','docker','inspect',name]).stdout
     if mode=='shared-readonly':
      pr=execphase(name,['sh','-ceu','if touch /cache/.readonly-probe 2>/dev/null; then exit 91; else echo NEGATIVE_WRITE_PROBE=PASSED; fi'],rd/'readonly-probe.log',deadline,parent); row['readonly_probe']=pr
      if pr['rc']: raise RuntimeError('readonly probe failure')
     for ph,argv in [('build',['sh','-ceu',f'cmake -S /src -B /work/build {FLAGS} && cmake --build /work/build --parallel 4']),('test',['ctest','--test-dir','/work/build','--output-on-failure'])]:
      b=CG.snapshot(cg); res=execphase(name,argv,rd/f'{ph}.log',deadline,parent); aft=CG.snapshot(cg); res['cgroup_before']=b;res['cgroup_after']=aft;res['cgroup_delta']=CG.delta(b,aft); row[ph]=res; dump(rd/f'{ph}-metrics.json',res); dump(OUT/'manifest.json',manifest)
      if res['rc']!=0: raise RuntimeError(f'{tag} {ph} failed rc={res["rc"]}')
      if ph=='build' and res['rc']==0:
       sb=execphase(name,['ccache','--show-log-stats'],rd/'build-ccache-stats.log',deadline,parent); row['build_stats']=sb; dump(rd/'build-pretest-record.json',{'build':res,'stats':sb,'at':time.time()}); dump(OUT/'manifest.json',manifest)
       if sb['rc']!=0: raise RuntimeError('pretest ccache stats failed')
     stats=execphase(name,['ccache','--show-stats','--show-log-stats'],rd/'ccache-stats-summary.log',deadline,parent); row['stats_phase']=stats; text=(rd/'ccache-stats-summary.log').read_text(errors='replace'); blocks=re.split(r'(?m)(?=^Cacheable calls:)',text); block=blocks[-1]
     for key,pat in [('hits',r'(?m)^\s*Hits:\s*(\d+)\s*/\s*(\d+)'),('calls',r'(?m)^\s*Cacheable calls:\s*(\d+)\s*/\s*(\d+)'),('misses',r'(?m)^\s*Misses:\s*(\d+)\s*/\s*(\d+)')]:
      m=re.search(pat,block); row[key]=[int(m.group(1)),int(m.group(2))] if m else None
     row['cache_after_sha256']=treehash(mountcache); row['cache_unchanged']=row['cache_before_sha256']==row['cache_after_sha256']; row['ctest_passed']='100% tests passed, 0 tests failed out of 53' in (rd/'test.log').read_text(errors='replace'); row['ctest_skipped']=(rd/'test.log').read_text(errors='replace').count('(Skipped)'); row['round_seconds']=time.time()-start; row['valid']=bool(row['ctest_passed'] and row['build']['rc']==0 and row['test']['rc']==0 and all(row[k] for k in ('hits','calls','misses')) and row['round_seconds']<=150); dump(OUT/'manifest.json',manifest)
    finally:
     run(['sudo','-n','docker','rm','-f',name],10); ACTIVE=None
    shutil.copy2(work/'ccache-stats.log',rd/'ccache-stats.log') if (work/'ccache-stats.log').exists() else None; shutil.copy2(work/'build/compile_commands.json',rd/'compile_commands.json') if (work/'build/compile_commands.json').exists() else None; shutil.rmtree(source); shutil.rmtree(work); shutil.rmtree(cache,ignore_errors=True)
  manifest['finished_at']=time.time(); manifest['seed_sha256_final']=treehash(SEED); dump(OUT/'manifest.json',manifest)
 except Exception as e:
  manifest['stop_reason']=repr(e); dump(OUT/'manifest.json',manifest); raise
 finally: cleanup('normal-finally')
if __name__=='__main__':
 try:main()
 except Exception as e:
  try:
   OUT.mkdir(parents=True,exist_ok=True); (OUT/'fatal.txt').write_text(repr(e)+'\n')
  except Exception as write_error:
   print('Failed to save fatal.txt: '+repr(write_error),file=sys.stderr)
  raise
