import sys,pathlib,os,socket,subprocess,json,time
root=pathlib.Path('/workspace/projects/agent-resource-sandbox');sys.path.insert(0,str(root/'.goal/p5-e2e-165f00b'));import e6_parallel_demo as demo
D=root/'experiments/p5-e2e-165f00b/lifecycle-corrected';D.mkdir(mode=0o755,exist_ok=False)
def cmd(*a):return subprocess.run(list(map(str,a)),capture_output=True,text=True,timeout=30)
for scenario in ('normal','oom','timeout'):
 workspace=D/(scenario+'-workspace');workspace.mkdir();cmd('sudo','-n','chown','11001:11001',workspace)
 sock=D/(scenario+'.sock');s=socket.socket(socket.AF_UNIX);s.bind(str(sock));os.chmod(sock,0o666)
 shim=D/(scenario+'-shim.py');shim.write_text('import time\nwhile True: time.sleep(10)\n');shim.chmod(0o644)
 cli=D/(scenario+'-cli');program={'normal':'import sys;sys.stdin.read();print("normal-probe")','oom':'import sys,time;sys.stdin.read();a=bytearray(900*1024*1024);time.sleep(2)','timeout':'import sys,time;sys.stdin.read();time.sleep(30)'}[scenario];cli.write_text('#!/usr/local/bin/python3\n'+program+'\n');cli.chmod(0o755)
 name='e6-p5lifecyc-'+scenario+'-planner'; log=D/(scenario+'.jsonl');begin=time.monotonic()
 try:rec=demo.role_container('planner',workspace,sock,shim,str(cli),'p5lifecyc-'+scenario,'probe',log,2);error=None
 except Exception as e:rec=None;error=repr(e)
 finally:s.close();sock.unlink(missing_ok=True)
 events=[json.loads(x) for x in log.read_text().splitlines()] if log.exists() else [];finished=[e for e in events if e.get('event')=='development_operation_finished'];inspect=cmd('sudo','-n','docker','inspect',name);print(json.dumps({'scenario':scenario,'error':error,'elapsed':time.monotonic()-begin,'finished':finished[-1] if finished else None,'inspect_rc':inspect.returncode,'inspect_err':inspect.stderr.strip()},default=str),flush=True)
 if inspect.returncode==0:
  print('UNEXPECTED_REMAINING_CONTAINER',name,flush=True);break
