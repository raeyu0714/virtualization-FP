#!/usr/bin/env python3
"""Bounded three-arm ccache resource comparison using the existing Docker policy."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'experiments/p4-valid-resource-comparison-20261129'
SRC=ROOT/'tools/third_party/ccache'
SEED=ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache'
IMAGE='sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff'
REV='14cda36b68ca5df18f78837e2f0a771009bdbb53'
sys.path.insert(0,str(ROOT/'scripts'))
import docker_resource_policy as policy
CG=policy._CGROUP
FLAGS=['-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DENABLE_TESTING=ON','-DENABLE_BENCHMARKS=OFF','-DDEPS=LOCAL','-DCCACHE_DEV_MODE=OFF','-DWARNINGS_AS_ERRORS=OFF','-DCMAKE_C_COMPILER_LAUNCHER=ccache','-DCMAKE_CXX_COMPILER_LAUNCHER=ccache']
RESERVE=12*1024**3
HARD_STOP=time.mktime(time.strptime('2026-11-29 03:50:03','%Y-%m-%d %H:%M:%S'))

def run(a,timeout=15):
    return subprocess.run(a,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
def write_json(p,x): p.write_text(json.dumps(x,indent=2,sort_keys=True)+'\n')
def tree_hash(root):
    h=hashlib.sha256()
    for p in sorted(root.rglob('*')):
        rel=p.relative_to(root).as_posix().encode()
        h.update(rel+b'\0')
        if p.is_file():
            h.update(b'F'+str(p.stat().st_size).encode()+b'\0')
            with p.open('rb') as f:
                for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
        elif p.is_dir(): h.update(b'D')
        elif p.is_symlink(): h.update(b'L'+os.readlink(p).encode())
    return h.hexdigest()
def mem_available():
    for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'): return int(line.split()[1])*1024
    return None
def container_cgroup(name):
    return policy._container_cgroup(name)
def check_safety(name,parent_path):
    avail=mem_available()
    if avail is None or avail<RESERVE:
        run(['sudo','-n','docker','kill',name]); raise RuntimeError(f'host MemAvailable below reserve: {avail}')
    v=policy._verify_container_limits(name,parent_path,4096,cpus='400000 100000',pids='512')
    if not v.get('verified'):
        run(['sudo','-n','docker','kill',name]); raise RuntimeError('live container isolation verification failed: '+repr(v))
    return avail,v

def docker_exec(name,argv,log,deadline,parent_path):
    t0=time.monotonic(); start_wall=time.time(); sampled_peak=0; samples=0
    with log.open('wb') as f:
        p=subprocess.Popen(['sudo','-n','docker','exec',name,*argv],stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
        while p.poll() is None:
            if time.monotonic()>deadline or time.time()>=HARD_STOP:
                run(['sudo','-n','docker','kill',name]); p.wait(timeout=8); return {'rc':124,'elapsed_s':time.monotonic()-t0,'start_unix':start_wall,'timed_out':True,'memory_current_sampled_peak_bytes':sampled_peak,'memory_peak_kind':'sampled memory.current; not kernel memory.peak'}
            check_safety(name,parent_path)
            cg=container_cgroup(name)
            if cg is None: raise RuntimeError('live container cgroup disappeared during phase')
            sample=CG.snapshot(cg); sampled_peak=max(sampled_peak,sample.get('memory_current_bytes') or 0); samples+=1
            time.sleep(.25)
        return {'rc':p.returncode,'elapsed_s':time.monotonic()-t0,'start_unix':start_wall,'timed_out':False,'memory_current_sampled_peak_bytes':sampled_peak,'memory_peak_sample_count':samples,'memory_peak_kind':'sampled memory.current; not kernel memory.peak'}
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    overall_started=time.monotonic()
    overall_deadline=overall_started+420
    if run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}}']).stdout.strip()!=IMAGE: raise RuntimeError('image ID mismatch')
    if run(['git','-C',str(SRC),'rev-parse','HEAD']).stdout.strip()!=REV or run(['git','-C',str(SRC),'status','--porcelain']).stdout.strip(): raise RuntimeError('source revision/cleanliness mismatch')
    if mem_available()<RESERVE: raise RuntimeError('host MemAvailable below reserve before start')
    parent=policy.create_parent_envelope('p4impact-'+uuid.uuid4().hex[:8],4096,8,64)
    prop=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x)
    parent_path=(pathlib.Path('/sys/fs/cgroup')/prop['ControlGroup'].lstrip('/')).resolve(strict=True)
    ps=CG.snapshot(parent_path)
    if ps['memory_max_bytes']!=4096*1024**2 or ps['memory_swap_max_bytes']!=0 or (parent_path/'cpu.max').read_text().strip()!='400000 100000': raise RuntimeError('parent limits mismatch '+repr(ps))
    manifest={'image_id':IMAGE,'source_revision':REV,'source_tree_sha256':subprocess.run(['git','-C',str(SRC),'archive','--format=tar','HEAD'],stdout=subprocess.PIPE,check=True).stdout and None,'seed_cache_path':str(SEED),'seed_cache_sha256':tree_hash(SEED),'parent_cgroup':str(parent_path),'parent_limits':ps,'groups':{},'started_at':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    # Reuse only the two fully completed cold rounds from r2; preserve their raw evidence in place.
    prior=json.loads((ROOT/'experiments/p4-cache-resource-impact-r2-20261129/manifest.json').read_text())
    reusable=[]
    for old in prior.get('groups',{}).get('private-cold',[]):
        if old.get('round') not in (1,2):
            continue
        testlog=pathlib.Path(old['path'])/'test.log'
        if old.get('wall_seconds',999)>180 or old.get('container_limit_verification',{}).get('verified') is not True or old.get('phases',{}).get('build',{}).get('rc')!=0 or old.get('phases',{}).get('test',{}).get('rc')!=0 or '100% tests passed, 0 tests failed out of 53' not in testlog.read_text(errors='replace') or old.get('stats_summary',{}).get('rc')!=0:
            raise RuntimeError('prior cold round failed strict reuse audit')
        reusable.append(old)
    if len(reusable)!=2: raise RuntimeError('expected exactly two reusable prior cold rounds')
    manifest['groups']['private-cold']=reusable
    manifest['reused_prior_rounds']=[{'path':r['path'],'round':r['round'],'wall_seconds':r['wall_seconds'],'evidence':'original r2 artifacts preserved'} for r in reusable]
    # Compute source archive digest without retaining archive.
    proc=subprocess.Popen(['git','-C',str(SRC),'archive','--format=tar','HEAD'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    hh=hashlib.sha256()
    for chunk in iter(lambda:proc.stdout.read(1024*1024),b''): hh.update(chunk)
    proc.wait(); manifest['source_tree_sha256']=hh.hexdigest()
    write_json(OUT/'manifest.json',manifest)
    groups=[('private-cold','cold'),('private-warm','warm'),('shared-readonly','shared')]
    # Build a compact safety report and preserve the exact current runner snapshot.
    (OUT/'runner-snapshot.py').write_text(pathlib.Path(__file__).read_text())
    seed_preparation={'path':str(SEED),'bytes':sum(p.stat().st_size for p in SEED.rglob('*') if p.is_file()),'sha256':tree_hash(SEED),'preparation':'existing seed; not rebuilt'}
    manifest['seed_preparation']=seed_preparation
    manifest['groups']={}
    serial=0; stop_reason=None
    try:
      for group,mode in groups:
        manifest['groups'][group]=[]
        for round_no in range(1,2):
          if time.monotonic() >= overall_deadline or time.time()>=HARD_STOP: raise RuntimeError('overall hard deadline reached before next round')
          serial+=1; stamp=time.strftime('%Y%m%dT%H%M%S'); rd=OUT/f'{group}-round{round_no}-{stamp}-{uuid.uuid4().hex[:4]}'; rd.mkdir()
          name=f'p4impact-{group[:5]}-{round_no}-{uuid.uuid4().hex[:6]}'
          cache=rd/'cache'
          round_started_mono=time.monotonic(); round_started_wall=time.time()
          prep={'seconds':0.0,'bytes':0,'round_start_before_prep_unix':round_started_wall}
          if mode=='cold': cache.mkdir(); cache.chmod(0o777)
          elif mode=='warm':
            tic=time.monotonic(); shutil.copytree(SEED,cache,copy_function=shutil.copy2); prep={'seconds':time.monotonic()-tic,'bytes':sum(p.stat().st_size for p in cache.rglob('*') if p.is_file())}
            for d in (p for p in cache.rglob('*') if p.is_dir()): d.chmod(0o777)
            for f in (p for p in cache.rglob('*') if p.is_file()): f.chmod(0o666)
            cache.chmod(0o777)
          work=rd/'work'; work.mkdir(); work.chmod(0o777)
          start_wall=round_started_wall; deadline=min(round_started_mono+180,overall_deadline)
          prep={'seconds':prep['seconds'],'bytes':prep['bytes'],'round_start_before_prep_unix':prep.get('round_start_before_prep_unix',start_wall)}
          row={'round':round_no,'name':name,'path':str(rd),'mode':mode,'cache_prep':prep,'start_unix':start_wall,'timeout_seconds':180,'phases':{},'samples':[],'overall_deadline_unix':time.time()+max(0,overall_deadline-time.monotonic())}
          before_hash=tree_hash(cache if mode!='shared' else SEED)
          mounts=['--mount',f'type=bind,src={SRC},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work']
          cache_mount=SEED if mode=='shared' else cache
          mounts += ['--mount',f'type=bind,src={cache_mount},dst=/cache'+(',readonly' if mode=='shared' else '')]
          env=['--env',f'MODE={mode}','--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1','--env','CCACHE_TEMPDIR=/tmp','--env','CCACHE_STATSLOG=/work/ccache-stats.log']
          if mode=='shared': env += ['--env','CCACHE_READONLY=true']
          cmd=['sudo','-n','docker','run','-d','--name',name,'--pull=never','--network=none','--cpus=4','--memory=4g','--memory-swap=4g','--pids-limit=512','--cgroup-parent',parent['unit'],'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777',*mounts,*env,IMAGE,'sh','-ceu','sleep 200']
          runres=run(cmd,10)
          if runres.returncode: raise RuntimeError(f'docker start failed: {runres.stderr}')
          manifest['groups'][group].append(row); write_json(OUT/'manifest.json',manifest)
          try:
            # verify ancestry and live limits before workload; retain cgroup through final telemetry
            avail,verification=check_safety(name,parent_path); cg=container_cgroup(name)
            if cg is None or parent_path not in cg.parents: raise RuntimeError('live cgroup ancestry unavailable')
            row['container_limit_verification']=verification; row['container_cgroup']=str(cg)
            row['docker_inspect_live']=run(['sudo','-n','docker','inspect',name]).stdout
            probe="if [ \"$MODE\" = shared ]; then if touch /cache/.readonly-probe 2>/dev/null; then exit 91; else echo NEGATIVE_WRITE_PROBE=PASSED; fi; fi"
            if mode=='shared':
              r=docker_exec(name,['sh','-ceu',probe],rd/'readonly-probe.log',deadline,parent_path)
              row['phases']['probe']=r
              if r['rc']: raise RuntimeError('readonly probe failed')
            for phase,argv in [('build',['sh','-ceu',f'cmake -S /src -B /tmp/build '+ ' '.join(FLAGS)+' && cmake --build /tmp/build --parallel 4']),('test',['ctest','--test-dir','/tmp/build','--output-on-failure'])]:
              check_safety(name,parent_path)
              snap0=CG.snapshot(cg); tic=time.monotonic()
              result=docker_exec(name,argv,rd/f'{phase}.log',deadline,parent_path)
              snap1=CG.snapshot(cg)
              result.update({'cgroup_before':snap0,'cgroup_after':snap1,'cgroup_delta':CG.delta(snap0,snap1)})
              row['phases'][phase]=result
              write_json(rd/f'{phase}-metrics.json',result)
              if result['rc']!=0: raise RuntimeError(f'{group} round {round_no} {phase} failed: {result}')
              write_json(OUT/'manifest.json',manifest)
            # Record authoritative per-round ccache stats to the mounted work directory.
            stats_result=docker_exec(name,['ccache','--show-stats','--show-log-stats'],rd/'ccache-stats-summary.log',deadline,parent_path)
            row['stats_summary']=stats_result
            stats_text=(rd/'ccache-stats-summary.log').read_text(errors='replace')
            import re
            hit=re.search(r'Hits:\\s+(\\d+)\\s*/\\s*(\\d+)',stats_text)
            row['cacheable_hit_rate_percent']=100.0*int(hit.group(1))/int(hit.group(2)) if hit and int(hit.group(2)) else None
            row['final_cgroup']=CG.snapshot(cg)
            if mode in ('warm','shared') and (row['cacheable_hit_rate_percent'] is None or row['cacheable_hit_rate_percent']<95):
              row['valid']=False
              row['cache_hit_threshold_stop']=True
              row['cache_sha256_before']=before_hash; row['cache_sha256_after']=tree_hash(cache if mode!='shared' else SEED)
              row['cache_unchanged']=(row['cache_sha256_before']==row['cache_sha256_after'])
              row['finish_unix']=time.time(); row['round_inclusive_seconds']=time.time()-round_started_wall
              row['stats_log_path']=str(work/'ccache-stats.log')
              write_json(OUT/'manifest.json',manifest)
              raise RuntimeError(f'cacheable hit rate below 95% for {mode}: {row["cacheable_hit_rate_percent"]}')
            row['finish_unix']=time.time(); row['wall_seconds']=row['finish_unix']-start_wall
            row['ctest_summary']=(rd/'test.log').read_text(errors='replace')[-12000:]
            row['stats_log_path']=str(work/'ccache-stats.log')
            row['valid']=True
            row['round_inclusive_seconds']=time.time()-round_started_wall
            if row['round_inclusive_seconds']>180 or time.time()>=HARD_STOP:
              row['valid']=False
              raise RuntimeError('inclusive round limit/deadline exceeded')
            write_json(OUT/'manifest.json',manifest)
          finally:
            # Keep container until measurements and records have been persisted.
            run(['sudo','-n','docker','rm','-f',name],10)
          if row.get('wall_seconds',999)>180: raise RuntimeError('round exceeded 180-second wall limit')
    except Exception as e:
      stop_reason=repr(e); manifest['stop_reason']=stop_reason
      write_json(OUT/'manifest.json',manifest)
    finally:
      manifest['finished_at']=time.strftime('%Y-%m-%dT%H:%M:%S%z')
      manifest['completed_round_counts']={k:sum(1 for r in v if r.get('valid') is True) for k,v in manifest['groups'].items()}
      manifest['stop_reason']=stop_reason
      write_json(OUT/'manifest.json',manifest)
      policy.remove_parent_envelope(parent)
    if stop_reason: raise RuntimeError(stop_reason)
if __name__=='__main__':
  try: main()
  except Exception as exc:
    OUT.mkdir(parents=True,exist_ok=True); (OUT/'fatal.txt').write_text(repr(exc)+'\n'); raise
