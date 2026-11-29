import importlib.util
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'p43_workload_adapter_20261129.py';sp=importlib.util.spec_from_file_location('p431final',p);a=importlib.util.module_from_spec(sp);sp.loader.exec_module(a)
def rows():
 return [dict(worker=x,exit_code=0,ctest_passed=True,container_absent=True,workspace_removed=True,limit_verification={'verified':True},launch_started_unix=i*2+1,finished_unix=i*2+2,queue_seconds=i) for i,x in enumerate(('A1','A2','B1','B2'))]
def test_protocol_separate_from_workload_failure():
 r=rows();r[2]['exit_code']=137;r[2]['ctest_passed']=False;r[2]['oom_verified']=True;r[2]['error']="RuntimeError('build failed rc=1')"
 for row in r: row['launch_started_unix']=1;row['finished_unix']=2
 sample={'snapshot':{'memory_current_bytes':1,'memory_peak_bytes':2,'cpu_stat':{'usage_usec':1,'nr_throttled':0,'throttled_usec':0},'memory_events':{'oom':1,'oom_kill':1},'memory_pressure':{'some':{'total':0}}}}
 v=a.four_worker_acceptance(r,'seed','seed',True,[sample]);assert v['protocol_valid'] and not v['workload_success'] and v['max_concurrency']==4
def test_missing_telemetry_or_cleanup_invalidates_protocol():
 r=rows();assert not a.four_worker_acceptance(r,'seed','seed',True,[])['protocol_valid']
 r[0]['container_absent']=False;assert not a.four_worker_acceptance(r,'seed','seed',True,[{'snapshot':{}}])['protocol_valid']
def test_wrong_seed_invalidates_protocol():
 assert not a.four_worker_acceptance(rows(),'one','two',True,[{'snapshot':{}}])['protocol_valid']
