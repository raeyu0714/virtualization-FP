import os,sys,time,json,subprocess,pathlib,shutil,hashlib,signal
R=pathlib.Path('/workspace/projects/agent-resource-sandbox'); O=R/'experiments/p4-python-complete-20261129'; S=R/'tools/third_party/TraceLab'; D=R/'.venv/lib/python3.12/site-packages'; IMAGE='python:3.12.8-slim'; LIMIT=time.monotonic()+360; active=None
O.mkdir(parents=True,exist_ok=True)
def call(args, timeout=20, check=True):
 p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=timeout)
 if check and p.returncode: raise RuntimeError(repr((args,p.returncode,p.stdout,p.stderr)))
 return p
def save(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def digest(root):
 h=hashlib.sha256()
 for p in sorted(root.rglob('*')):
  rel=p.relative_to(root).as_posix();h.update(rel.encode()+b'\0')
  if p.is_symlink():h.update(b'L'+os.readlink(p).encode())
  elif p.is_file():
   h.update(b'F');
   with p.open('rb') as f:
    for b in iter(lambda:f.read(1048576),b''):h.update(b)
  elif p.is_dir():h.update(b'D')
 return h.hexdigest()
def cleanup():
 global active
 if active:call(['sudo','-n','docker','rm','-f',active],10,False);active=None
signal.signal(signal.SIGTERM,lambda s,f:(cleanup(),sys.exit(124)))
try:
 before=digest(D);save(O/'seed-before.json',{'sha256':before}); results=[]
 for mode in ('private','shared'):
  t=time.monotonic(); deadline=min(t+150,LIMIT); rd=O/mode;rd.mkdir(); dep=rd/'deps' if mode=='private' else D
  if mode=='private':shutil.copytree(D,dep,symlinks=True,copy_function=shutil.copy2)
  prep=time.monotonic()-t
  du=call(['du','-s','-B1',str(dep)]).stdout; logical=call(['du','-s','-B1','--apparent-size',str(dep)]).stdout
  name='p4py-'+mode+'-20261129';active=name
  cmd=['sudo','-n','docker','run','-d','--pull=never','--name',name,'--network=none','--cpus=4','--memory=4g','--memory-swap=4g','--pids-limit=512','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--tmpfs','/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777','--mount',f'type=bind,src={S},dst=/src,readonly','--mount',f'type=bind,src={dep},dst=/deps,readonly','-e','PYTHONPATH=/deps','-e','PYTHONDONTWRITEBYTECODE=1','-e','PYTEST_DISABLE_PLUGIN_AUTOLOAD=1','-w','/src',IMAGE,'sleep','180']
  save(rd/'docker-command.json',cmd); call(cmd,15);pid=int(call(['sudo','-n','docker','inspect','-f','{{.State.Pid}}',name]).stdout);cgline=pathlib.Path(f'/proc/{pid}/cgroup').read_text().strip().split('::')[-1];cg=pathlib.Path('/sys/fs/cgroup')/cgline.lstrip('/')
  limits={k:(cg/k).read_text().strip() for k in ('memory.max','memory.swap.max','cpu.max','pids.max')};save(rd/'limits.json',limits)
  if limits!={'memory.max':'4294967296','memory.swap.max':'0','cpu.max':'400000 100000','pids.max':'512'}:raise RuntimeError('isolation mismatch '+repr(limits))
  probe=call(['sudo','-n','docker','exec',name,'sh','-c','if touch /deps/.p4pilot_write_probe 2>/dev/null; then rm /deps/.p4pilot_write_probe; exit 1; else echo readonly-enforced; fi'],10);(rd/'readonly-probe.log').write_text(probe.stdout)
  argv=['sudo','-n','docker','exec',name,'python','-m','pytest','-q','-p','no:cacheprovider','--basetemp=/tmp/pytest-tmp','scripts/tests/test_codex_round_boundary.py','scripts/tests/test_merge_round_traces.py','scripts/tests/test_codex_prompt_0147.py'];save(rd/'pytest-command.json',argv)
  cpu0=(cg/'cpu.stat').read_text();t0=time.monotonic(); samples=[]
  with (rd/'pytest.stdout').open('wb') as out,(rd/'pytest.stderr').open('wb') as err:
   p=subprocess.Popen(argv,stdout=out,stderr=err,stdin=subprocess.DEVNULL)
   while p.poll() is None:
    if time.monotonic()>deadline:
     call(['sudo','-n','docker','kill',name],10,False);p.wait(timeout=10);break
    av=int(next(x.split()[1] for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')))*1024
    if av<8*1024**3:call(['sudo','-n','docker','kill',name],10,False);p.wait(timeout=10);raise RuntimeError('host memory reserve')
    samples.append({'t':time.monotonic()-t0,'memory_current':int((cg/'memory.current').read_text())});time.sleep(.1)
  wall=time.monotonic()-t0;cpu1=(cg/'cpu.stat').read_text();peak=(cg/'memory.peak').read_text().strip();save(rd/'samples.json',samples)
  row={'mode':mode,'prep_seconds':prep,'pytest_wall_seconds':wall,'end_to_end_seconds':time.monotonic()-t,'cpu_before':cpu0,'cpu_after':cpu1,'memory_peak_bytes':int(peak),'sampled_peak_bytes':max((x['memory_current'] for x in samples),default=None),'pytest_exit_code':p.returncode,'dependency_disk_allocated_bytes':int(du.split()[0]),'dependency_apparent_bytes':int(logical.split()[0]),'extra_disk_bytes':int(du.split()[0]) if mode=='private' else 0,'limits':limits};results.append(row);save(rd/'result.json',row);save(O/'results.json',results)
  cleanup()
  if mode=='private':shutil.rmtree(dep)
  save(rd/'cleanup.json',{'container_absent':call(['sudo','-n','docker','inspect',name],10,False).returncode!=0,'private_copy_removed':not dep.exists() if mode=='private' else None})
 after=digest(D);save(O/'seed-after.json',{'sha256':after,'unchanged':before==after})
except BaseException as e:
 print(repr(e),file=sys.stderr);cleanup();raise
