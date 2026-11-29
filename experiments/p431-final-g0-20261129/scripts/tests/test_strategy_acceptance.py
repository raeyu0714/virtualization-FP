import importlib.util
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'p43_workload_adapter_20261129.py'; spec=importlib.util.spec_from_file_location('strategy',p); a=importlib.util.module_from_spec(spec); spec.loader.exec_module(a)
sample={'snapshot':{'memory_current_bytes':1,'memory_peak_bytes':2,'cpu_stat':{'usage_usec':1,'nr_throttled':0,'throttled_usec':0},'memory_events':{'oom':0,'oom_kill':0},'memory_pressure':{'some':{'total':0}}}}
def rows(overlap):
 return [dict(worker=x,exit_code=0,ctest_passed=True,container_absent=True,workspace_removed=True,limit_verification={'verified':True},launch_started_unix=1 if overlap else i*2+1,finished_unix=2 if overlap else i*2+2,queue_seconds=i,reservation_mb=2048) for i,x in enumerate(('A1','A2','B1','B2'))]
def check(r,arm,budget=2432): return a.four_worker_acceptance(r,'seed','seed',True,[sample],arm,budget,4)
def test_admission_serial_reservations(): assert check(rows(False),'memory_admission')['protocol_valid']
def test_admission_overlap_over_budget(): assert not check(rows(True),'memory_admission')['protocol_valid']
def test_fixed_overcommit_valid(): assert check(rows(True),'fixed_concurrency')['protocol_valid']
def test_fixed_rejects_over_limit():
 r=rows(True);assert not a.four_worker_acceptance(r,'seed','seed',True,[sample],'fixed_concurrency',2432,3)['protocol_valid']
def test_oom_cannot_mask_infra_error():
 r=rows(True);r[0].update(exit_code=1,oom_verified=True,error='PermissionError(13)');assert not check(r,'fixed_concurrency')['protocol_valid']
