#!/usr/bin/env python3
import pathlib,sys,subprocess,importlib.util
p=pathlib.Path('/workspace/projects/agent-resource-sandbox/experiments/p431-final-g0-stage/scripts/p43_workload_adapter_20261129.py')
spec=importlib.util.spec_from_file_location('adapter_probe',p); a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
before=a.tree_hash(a.SEED)
script='id; test -r /cache; find /cache -type f -exec sh -ceu \'test -r "$1"; dd if="$1" of=/dev/null bs=1 count=1 2>/dev/null; echo shared_read_pass\' sh {} + | grep -q shared_read_pass; if ( : > /cache/.arsb-probe-$$ ) 2>/dev/null; then echo shared_write_unexpected; exit 1; else echo shared_read_and_write_rejected; fi'
cmd=['sudo','-n','docker','run','--rm','--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--user','65534:65534','--mount',f'type=bind,src={a.SEED},dst=/cache,readonly','--entrypoint','sh',a.IMAGE,'-ceu',script]
r=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=90);after=a.tree_hash(a.SEED)
print('returncode',r.returncode,'seed_before',before,'seed_after',after,'seed_unchanged',before==after);print('stdout',r.stdout);print('stderr',r.stderr,file=sys.stderr)
sys.exit(0 if r.returncode==0 and before==after else 1)
