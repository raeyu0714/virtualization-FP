#!/usr/bin/env python3
"""Bounded three-arm ccache resource comparison using the existing Docker policy."""
import hashlib, json, os, pathlib, shutil, signal, subprocess, sys, time, uuid
ROOT=pathlib.Path(__file__).resolve().parents[1]
OUT=ROOT/'experiments/p4-final-resource-comparison-20261129'
SRC=ROOT/'tools/third_party/ccache'
SEED=ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/seed-cache'
IMAGE='sha256:28c37cb05fcdcde295188ac7ac674bb98ee7c8048b4e9fd0e28045b8edd224ff'
REV='14cda36b68ca5df18f78837e2f0a771009bdbb53'
sys.path.insert(0,str(ROOT/'scripts'))
import docker_resource_policy as policy
CG=policy._CGROUP
FLAGS=['-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DENABLE_TESTING=ON','-DENABLE_BENCHMARKS=OFF','-DDEPS=LOCAL','-DCCACHE_DEV_MODE=OFF','-DWARNINGS_AS_ERRORS=OFF','-DCMAKE_C_COMPILER_LAUNCHER=ccache','-DCMAKE_CXX_COMPILER_LAUNCHER=ccache']
RESERVE=8*1024**3
HARD_STOP=time.mktime(time.strptime('2026-11-29 04:56:19','%Y-%m-%d %H:%M:%S'))
ACTIVE_NAME=None
ACTIVE_PARENT=None
CLEANUP_LOG=None

def scoped_cleanup(reason):
    global ACTIVE_NAME, ACTIVE_PARENT
    record={'reason':reason,'at':time.time(),'container':ACTIVE_NAME,'parent':ACTIVE_PARENT,'before':{},'after':{}}
    try:
        if ACTIVE_NAME:
            record['before']['container']=run(['sudo','-n','docker','inspect','--format','{{.State.Status}}',ACTIVE_NAME],3).stdout.strip()
            run(['sudo','-n','docker','kill',ACTIVE_NAME],3)
            run(['sudo','-n','docker','rm','-f',ACTIVE_NAME],5)
            record['after']['container']=run(['sudo','-n','docker','inspect','--format','{{.State.Status}}',ACTIVE_NAME],3).stderr.strip() or 'absent'
    except Exception as e: record['container_cleanup_error']=repr(e)
    try:
        if ACTIVE_PARENT:
            record['before']['parent_active']=run(['sudo','-n','systemctl','is-active',ACTIVE_PARENT['unit']],3).stdout.strip()
            policy.remove_parent_envelope(ACTIVE_PARENT)
            record['after']['parent_active']=run(['sudo','-n','systemctl','is-active',ACTIVE_PARENT['unit']],3).stdout.strip() or 'inactive'
    except Exception as e: record['parent_cleanup_error']=repr(e)
    if CLEANUP_LOG:
        with open(CLEANUP_LOG,'a') as f: f.write(json.dumps(record,sort_keys=True)+'\n')

def handle_signal(signum,frame):
    scoped_cleanup('signal '+str(signum))
    raise SystemExit(128+signum)

signal.signal(signal.SIGTERM,handle_signal)
signal.signal(signal.SIGINT,handle_signal)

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
    global ACTIVE_PARENT, CLEANUP_LOG
    OUT.mkdir(parents=True,exist_ok=True)
    overall_started=time.monotonic()
    overall_deadline=overall_started+480
    CLEANUP_LOG=OUT/'cleanup.jsonl'
    (OUT/'runner-snapshot.py').write_text(pathlib.Path(__file__).read_text())
    (OUT/'run-command.txt').write_text('timeout --signal=TERM --kill-after=8s 480s python3 scripts/p4_cache_resource_impact_20261129.py\n')
    if run(['sudo','-n','docker','image','inspect',IMAGE,'--format','{{.Id}}']).stdout.strip()!=IMAGE: raise RuntimeError('image ID mismatch')
    if run(['git','-C',str(SRC),'rev-parse','HEAD']).stdout.strip()!=REV or run(['git','-C',str(SRC),'status','--porcelain']).stdout.strip(): raise RuntimeError('source revision/cleanliness mismatch')
    if mem_available()<RESERVE: raise RuntimeError('host MemAvailable below reserve before start')
    parent=policy.create_parent_envelope('p4impact-'+uuid.uuid4().hex[:8],4096,8,64)
    ACTIVE_PARENT=parent
    prop=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x)
    parent_path=(pathlib.Path('/sys/fs/cgroup')/prop['ControlGroup'].lstrip('/')).resolve(strict=True)
    ps=CG.snapshot(parent_path)
    if ps['memory_max_bytes']!=4096*1024**2 or ps['memory_swap_max_bytes']!=0 or (parent_path/'cpu.max').read_text().strip()!='400000 100000': raise RuntimeError('parent limits mismatch '+repr(ps))
    manifest={'image_id':IMAGE,'source_revision':REV,'source_tree_sha256':None,'seed_cache_path':str(SEED),'seed_cache_sha256':tree_hash(SEED),'parent_cgroup':str(parent_path),'parent_limits':ps,'groups':{},'started_at':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    manifest['historical_attempts_not_reused']=['experiments/p4-cache-resource-impact-r2-20261129','experiments/p4-cache-resource-impact-r3-20261129']
    # Compute source archive digest without retaining archive.
    proc=subprocess.Popen(['git','-C',str(SRC),'archive','--format=tar','HEAD'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    hh=hashlib.sha256()
    for chunk in iter(lambda:proc.stdout.read(1024*1024),b''): hh.update(chunk)
    proc.wait(); manifest['source_tree_sha256']=hh.hexdigest()
    seed_preparation={'path':str(SEED),'bytes':sum(p.stat().st_size for p in SEED.rglob('*') if p.is_file()),'sha256':tree_hash(SEED),'preparation':'existing seed; not rebuilt','original_seed_result':(ROOT/'experiments/p4-shared-cache-minimal-20261129/attempt-20261129T022202/p4-shared-seed-20261129-result.json').read_text()}
    manifest['seed_preparation']=seed_preparation
    groups=[('shared-readonly','shared'),('private-warm','warm'),('private-cold','cold')]
    manifest['groups']={}
    serial=0; stop_reason=None
    try:
      for group,mode in groups:
        manifest['groups'][group]=[]
        for round_no in range(1,2):
          if time.monotonic() >= overall_deadline or time.time()>=HARD_STOP: raise RuntimeError('overall hard deadline reached before next round')
          serial+=1; stamp=time.strftime('%Y%m%dT%H%M%S'); rd=OUT/f'{group}-round{round_no}-{stamp}-{uuid.uuid4().hex[:4]}'; rd.mkdir()
          name=f'p4impact-{group[:5]}-{round_no}-{uuid.uuid4().hex[:6]}'
          ACTIVE_NAME=name
          cache=rd/'cache'
          round_started_mono=time.monotonic(); round_started_wall=time.time()
          deadline=min(round_started_mono+120,overall_deadline)
          prep={'seconds':0.0,'bytes':0,'round_start_before_prep_unix':round_started_wall}
          if mode=='cold': cache.mkdir(); cache.chmod(0o777)
          elif mode=='warm':
            tic=time.monotonic(); shutil.copytree(SEED,cache,copy_function=shutil.copy2); prep={'seconds':time.monotonic()-tic,'bytes':sum(p.stat().st_size for p in cache.rglob('*') if p.is_file())}
            for d in (p for p in cache.rglob('*') if p.is_dir()): d.chmod(0o777)
            for f in (p for p in cache.rglob('*') if p.is_file()): f.chmod(0o666)
            cache.chmod(0o777)
          if time.monotonic()>deadline or time.time()>=HARD_STOP: raise RuntimeError('round deadline during preparation')
          work=rd/'work'; work.mkdir(); work.chmod(0o777)
          start_wall=round_started_wall
          prep={'seconds':prep['seconds'],'bytes':prep['bytes'],'round_start_before_prep_unix':prep.get('round_start_before_prep_unix',start_wall)}
          row={'round':round_no,'name':name,'path':str(rd),'mode':mode,'cache_prep':prep,'start_unix':start_wall,'timeout_seconds':120,'phases':{},'samples':[],'overall_deadline_unix':time.time()+max(0,overall_deadline-time.monotonic())}
          before_hash=tree_hash(cache if mode!='shared' else SEED)
          mounts=['--mount',f'type=bind,src={SRC},dst=/src,readonly','--mount',f'type=bind,src={work},dst=/work']
          cache_mount=SEED if mode=='shared' else cache
          mounts += ['--mount',f'type=bind,src={cache_mount},dst=/cache'+(',readonly' if mode=='shared' else '')]
          env=['--env',f'MODE={mode}','--env','CCACHE_DIR=/cache','--env','CCACHE_BASEDIR=/src','--env','CCACHE_NODIRECT=1','--env','CCACHE_TEMPDIR=/tmp','--env','CCACHE_STATSLOG=/work/ccache-stats.log']
          if mode=='shared': env += ['--env','CCACHE_READONLY=true']
          cmd=['sudo','-n','docker','run','-d','--name',name,'--pull=never','--network=none','--cpus=4','--memory=4g','--memory-swap=4g','--pids-limit=512','--cgroup-parent',parent['unit'],'--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=3g,mode=1777',*mounts,*env,IMAGE,'sh','-ceu','sleep 200']
          runres=run(cmd,10)
          if runres.returncode: raise RuntimeError(f'docker start failed: {runres.stderr}')
          try:
            manifest['groups'][group].append(row); write_json(OUT/'manifest.json',manifest)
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
            for phase,argv in [('build',['sh','-ceu',f'cmake -S /src -B /work/build '+ ' '.join(FLAGS)+' && cmake --build /work/build --parallel 4']),('test',['ctest','--test-dir','/work/build','--output-on-failure'])]:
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
            # --show-stats then --show-log-stats emit two blocks; parse only log stats.
            stats_blocks=re.split(r'(?m)(?=^Cacheable calls:)',stats_text)
            log_stats=stats_blocks[-1]
            hit=re.search(r'(?m)^\s*Hits:\s*(\d+)\s*/\s*(\d+)',log_stats)
            calls=re.search(r'(?m)^\s*Cacheable calls:\s*(\d+)\s*/\s*(\d+)',log_stats)
            misses=re.search(r'(?m)^\s*Misses:\s*(\d+)\s*/\s*(\d+)',log_stats)
            row['cacheable_hits']=int(hit.group(1)) if hit else None
            row['cacheable_hit_denominator']=int(hit.group(2)) if hit else None
            row['cacheable_calls']=int(calls.group(1)) if calls else None
            row['cacheable_misses']=int(misses.group(1)) if misses else None
            row['cacheable_hit_rate_percent']=100.0*row['cacheable_hits']/row['cacheable_hit_denominator'] if row['cacheable_hit_denominator'] else None
            if not hit or not calls or not misses:
              row['valid']=False; row['stats_parse_error']='missing cacheable hits/calls/misses denominator'; write_json(OUT/'manifest.json',manifest); raise RuntimeError(row['stats_parse_error'])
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
            row['ctest_summary']=(rd/'test.log').read_text(errors='replace')[-12000:] if (rd/'test.log').exists() else ''
            row['finish_unix']=time.time(); row['wall_seconds']=row['finish_unix']-start_wall
            row['stats_log_path']=str(work/'ccache-stats.log')
            testlog=(rd/'test.log').read_text(errors='replace') if (rd/'test.log').exists() else ''
            row['ctest_passed']='100% tests passed, 0 tests failed out of 53' in testlog
            row['ctest_skipped_count']=testlog.count('(Skipped)')
            row['valid']=row['ctest_passed'] and row['round_inclusive_seconds']<=120
            row['round_inclusive_seconds']=time.time()-round_started_wall
            if row['round_inclusive_seconds']>120 or time.time()>=HARD_STOP:
              row['valid']=False
              raise RuntimeError('inclusive round limit/deadline exceeded')
            write_json(OUT/'manifest.json',manifest)
          finally:
            # Keep container until measurements and records have been persisted.
            run(['sudo','-n','docker','rm','-f',name],10)
            ACTIVE_NAME=None
          if row.get('wall_seconds',999)>120: raise RuntimeError('round exceeded 120-second wall limit')
    except Exception as e:
      stop_reason=repr(e); manifest['stop_reason']=stop_reason
      write_json(OUT/'manifest.json',manifest)
    finally:
      manifest['finished_at']=time.strftime('%Y-%m-%dT%H:%M:%S%z')
      manifest['completed_round_counts']={k:sum(1 for r in v if r.get('valid') is True) for k,v in manifest['groups'].items()}
      manifest['stop_reason']=stop_reason
      write_json(OUT/'manifest.json',manifest)
      policy.remove_parent_envelope(parent)
      ACTIVE_PARENT=None
    if stop_reason: raise RuntimeError(stop_reason)
if __name__=='__main__':
  try: main()
  except Exception as exc:
    OUT.mkdir(parents=True,exist_ok=True); (OUT/'fatal.txt').write_text(repr(exc)+'\n'); raise
