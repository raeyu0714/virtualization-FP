#!/usr/bin/env python3
"""Bounded one-shot build-environment validation via existing P2 dispatcher."""
import hashlib, json, os, pathlib, subprocess, sys, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'experiments/p4-build-env-20261129'
SRC=ROOT/'tools/third_party/ccache'
BASE='rust:1.88-bookworm@sha256:af306cfa71d987911a781c37b59d7d67d934f49684058f96cf72079c3626bfe0'
IMAGE='agent-resource-sandbox/p4-build-env:20261129'
def run(a,timeout=20,**kw): return subprocess.run(a,text=True,capture_output=True,timeout=timeout,**kw)
def digest(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1048576),b''): h.update(b)
 return h.hexdigest()
def mem():
 return int(next(l.split()[1] for l in pathlib.Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))*1024
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 if mem()<8*1024**3: raise RuntimeError('STOP: host MemAvailable below 8GiB')
 rev=run(['git','-C',str(SRC),'rev-parse','HEAD']).stdout.strip()
 dirty=run(['git','-C',str(SRC),'status','--porcelain']).stdout.strip()
 if rev!='14cda36b68ca5df18f78837e2f0a771009bdbb53' or dirty: raise RuntimeError('source pin/clean check failed')
 # Build dedicated image under finite project-owned cgroup; no source or secrets mounted.
 runid=uuid.uuid4().hex[:10]; policy=ROOT/'scripts/docker_resource_policy.py'
 image_cmd=['sudo','-n','systemd-run','--system','--scope','--unit=p4img-'+runid,'-p','MemoryMax=2G','-p','MemorySwapMax=0','-p','CPUQuota=200%','-p','TasksMax=128','docker','build','--network=host','-f',str(ROOT/'tools/p4-build-env/Dockerfile'),'-t',IMAGE,str(ROOT)]
 # Do not rebuild a successfully created image after a later validation failure.
 if run(['sudo','-n','docker','image','inspect',IMAGE],timeout=10).returncode:
  p=run(image_cmd,timeout=300)
  (OUT/'image-build.log').write_text(p.stdout+'\\n'+p.stderr)
  if p.returncode: raise RuntimeError('dedicated image build failed, rc='+str(p.returncode))
 inspect=run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}} {{json .RepoDigests}}'],timeout=10)
 if inspect.returncode: raise RuntimeError('image digest inspection failed')
 image_id=inspect.stdout.split()[0]
 # Hash image config id and pin all subsequent container invocations by immutable ID.
 manifest={'base_image':BASE,'built_image_tag':IMAGE,'built_image_inspect':inspect.stdout.strip(),'image_id':image_id,'source_revision':rev,'source_clean':True,'source_sha256':None,'host_memavailable_bytes':mem(),'limits':{'parent_memory_mb':1024,'parent_swap_mb':0,'parent_cpu_percent':200,'parent_pids':80,'child_memory_mb':768,'child_swap_mb':0,'child_cpus':'1.5','child_pids':64}}
 (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
 # Use P2's exact parent-slice and live cgroup verification helpers, then run one bounded worker.
 sys.path.insert(0,str(ROOT/'scripts'))
 import docker_resource_policy as pol
 parent=pol.create_parent_envelope('p4env-'+runid,1024,1,64)
 try:
  props=parent['properties'];
  propmap=dict(line.split('=',1) for line in props.splitlines() if '=' in line)
  cg=pathlib.Path('/sys/fs/cgroup')/propmap['ControlGroup'].lstrip('/')
  cg=cg.resolve(strict=True)
  snap=pol._CGROUP.snapshot(cg); expected={'memory_max_bytes':1024*1024**2,'memory_swap_max_bytes':0,'pids_max':80}
  if any(snap.get(k)!=v for k,v in expected.items()): raise RuntimeError('parent limit verification failed '+repr(snap))
  work=OUT/'workspace'; work.mkdir(exist_ok=True)
  cache=OUT/'seed-cache'; cache.mkdir(exist_ok=True)
  cache.chmod(0o777)
  # Seed the cache in the SAME exact built image digest; retain only cache and concise log.
  seed_name='p4seed-'+runid
  seed=['sudo','-n','docker','run','--rm','--name',seed_name,'--pull=never','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','65534:65534','--memory','768m','--memory-swap','768m','--cpus','1.5','--pids-limit','64','--cgroup-parent',parent['unit'],'--tmpfs','/tmp:rw,exec,nosuid,nodev,size=1600m,mode=1777','--mount',f'type=bind,src={SRC},dst=/src,readonly','--mount',f'type=bind,src={cache},dst=/cache','--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1',image_id,'sh','-ceu','ccache --version; cmake --version; ninja --version; ctest --version; cmake -S /src -B /tmp/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /tmp/build --parallel 2; ccache --show-stats -v']
  t=time.monotonic(); sp=subprocess.Popen(seed,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); samples=[]; verified=False
  while sp.poll() is None:
   if mem()<8*1024**3: sp.kill(); raise RuntimeError('STOP: host reserve breached')
   ss=pol._live_snapshot(seed_name)
   if ss.get('available'):
    v=pol._verify_container_limits(seed_name,cg,768,cpus='150000 100000',pids='64')
    if not v.get('verified'): sp.kill(); raise RuntimeError('STOP: seed isolation verification failed '+repr(v))
    verified=True; samples.append(ss)
   time.sleep(.1)
  sout=sp.communicate()[0]; (OUT/'seed.log').write_text(sout); manifest['seed_elapsed_seconds']=time.monotonic()-t; manifest['seed_exit']=sp.returncode; manifest['seed_live_sample_count']=len(samples); manifest['seed_samples']=samples[-2:]; manifest['seeded_same_image_id']=image_id
  if sp.returncode or not verified: raise RuntimeError('seed phase failed or lacked live isolation verification')
  # Freeze seed cache, then prove the same image can mount cache readonly and workspace independently.
  for f in cache.rglob('*'):
   if f.is_file(): f.chmod(0o444)
  for d in sorted((x for x in cache.rglob('*') if x.is_dir()),reverse=True): d.chmod(0o555)
  cache.chmod(0o555)
  testname='p4test-'+runid
  script='set -eu; test -w /work; if touch /cache/.write-test 2>/dev/null; then exit 91; fi; printf "IMAGE=%s\\n" "$(cat /etc/os-release | head -1)"; ccache --version; cmake --version; ninja --version; ctest --version; printf "BEFORE\\n"; ccache --show-stats -v; cmake -S /src -B /tmp/build -G Ninja -DCMAKE_BUILD_TYPE=Release -DENABLE_TESTING=ON -DENABLE_BENCHMARKS=OFF -DDEPS=LOCAL -DWARNINGS_AS_ERRORS=OFF -DCMAKE_C_COMPILER_LAUNCHER=ccache -DCMAKE_CXX_COMPILER_LAUNCHER=ccache; cmake --build /tmp/build --parallel 2; printf "BUILD_DONE\\n"; ctest --test-dir /tmp/build --output-on-failure; printf "AFTER\\n"; ccache --show-stats -v; sha256sum /tmp/build/ccache /tmp/build/unittest; cat /sys/fs/cgroup/cpu.stat; cat /sys/fs/cgroup/memory.peak; cat /sys/fs/cgroup/pids.peak'
  cache_start=time.monotonic(); name='p4test-'+runid
  args=['sudo','-n','docker','run','--rm','--name',name,'--pull=never','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','65534:65534','--memory','768m','--memory-swap','768m','--cpus','1.5','--pids-limit','64','--cgroup-parent',parent['unit'],'--tmpfs','/tmp:rw,exec,nosuid,nodev,size=1600m,mode=1777','--mount',f'type=bind,src={SRC},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work','--mount',f'type=bind,src={cache},dst=/cache,readonly','--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1',image_id,'sh','-ceu',script]
  tp=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True); ts=[]; verified=False
  while tp.poll() is None:
   if mem()<8*1024**3: tp.kill(); raise RuntimeError('STOP: host reserve breached')
   ss=pol._live_snapshot(name)
   if ss.get('available'):
    v=pol._verify_container_limits(name,cg,768,cpus='150000 100000',pids='64')
    if not v.get('verified'): tp.kill(); raise RuntimeError('STOP: worker isolation verification failed '+repr(v))
    verified=True; ts.append(ss)
   time.sleep(.1)
  out=tp.communicate()[0]; (OUT/'build-test.log').write_text(out); manifest['build_test_exit']=tp.returncode; manifest['build_test_wall_seconds']=time.monotonic()-cache_start; manifest['worker_live_sample_count']=len(ts); manifest['worker_samples']=ts[-3:]; manifest['workspace_independent']=True; manifest['cache_mount_readonly']=True; manifest['readonly_probe_passed']='BUILD_DONE' in out; manifest['test_passed']='100% tests passed' in out; manifest['output_sha256']=[l for l in out.splitlines() if len(l.split())==2 and len(l.split()[0])==64]; manifest['cache_stats_lines']=[l for l in out.splitlines() if any(k in l.lower() for k in ('cache hit','cache miss','files in cache','cache size'))]; manifest['worker_isolation_verified']=verified
  if tp.returncode or not verified or not manifest['test_passed']: raise RuntimeError('worker build/test or isolation verification failed')
 finally:
  pol.remove_parent_envelope(parent)
 manifest['cleanup']='project parent slice removed; dedicated image retained'; (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
 print(json.dumps(manifest,indent=2))
if __name__=='__main__':
 try: main()
 except Exception as e:
  OUT.mkdir(parents=True,exist_ok=True); (OUT/'failure.txt').write_text(repr(e)+'\n'); raise
