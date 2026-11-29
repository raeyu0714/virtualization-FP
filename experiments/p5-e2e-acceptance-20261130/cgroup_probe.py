import importlib.util,sys,pathlib,subprocess,json,uuid
ROOT=pathlib.Path('/workspace/projects/agent-resource-sandbox');stage=ROOT/'experiments/p431-g123-db857f8-stage/scripts';sys.path.insert(0,str(stage));spec=importlib.util.spec_from_file_location('policy',stage/'docker_resource_policy.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
run='p5boundary'+uuid.uuid4().hex[:8];unit='arsb-'+run+'.slice';name=run+'-worker';parent=None;cg=None;out={}
def cmd(*a):return subprocess.run(list(map(str,a)),capture_output=True,text=True,timeout=25)
try:
 parent=p.create_parent_envelope(run,256,1,32,cpu_quota_percent=100);props=dict(x.split('=',1) for x in parent['properties'].splitlines() if '=' in x);cg=(pathlib.Path('/sys/fs/cgroup')/props['ControlGroup'].lstrip('/')).resolve(strict=True);out['parent_unit']=unit;out['parent_path']=str(cg);out['parent_properties']=parent['properties'];out['parent_limits']={x:(cg/x).read_text().strip() for x in ('cpu.max','memory.max','memory.swap.max','pids.max')}
 launch=cmd('sudo','-n','docker','run','-d','--name',name,'--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','11003:11003','--cgroup-parent',unit,'--memory=64m','--memory-swap=64m','--cpus=0.5','--pids-limit=32','python:3.12.8-slim@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0','sleep','25');out['launch_rc']=launch.returncode;out['launch_err']=launch.stderr;assert launch.returncode==0
 child=p._container_cgroup(name);out['child_path']=str(child);out['child_limits']={x:(child/x).read_text().strip() for x in ('cpu.max','memory.max','memory.swap.max','pids.max')};out['verify']=p._verify_container_limits(name,cg,64,cpus='50000 100000',pids='32');out['ancestry_ok']=cg in child.parents;assert out['verify']['verified'] and out['ancestry_ok'];assert out['parent_limits']['cpu.max']=='100000 100000' and out['parent_limits']['memory.max']==str(256*1024*1024) and out['parent_limits']['memory.swap.max']=='0';out['status']='PASS'
except Exception as e:out['status']='FAIL';out['error']=repr(e)
finally:
 check=cmd('sudo','-n','docker','inspect',name)
 if check.returncode==0:rm=cmd('sudo','-n','docker','rm','-f',name);out['container_rm_rc']=rm.returncode
 else:out['container_rm_rc']='not found before cleanup'
 chk=cmd('sudo','-n','docker','inspect',name);out['container_absent']='no such' in chk.stderr.lower()
 try:
  if parent:p.remove_parent_envelope(parent)
  out['parent_absent']=bool(cg and not cg.exists()) and not pathlib.Path('/run/systemd/system',unit).exists()
 except Exception as e:out['cleanup_error']=repr(e)
print(json.dumps(out,indent=2));sys.exit(0 if out.get('status')=='PASS' and out.get('container_absent') and out.get('parent_absent') else 1)
