import importlib.util
from pathlib import Path
import threading,time
P=Path(__file__).resolve().parents[1]/'p43_workload_adapter_20261129.py'
spec=importlib.util.spec_from_file_location('p431_adapter',P);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def test_four_configurations_have_identical_tasks_and_limits():
 configs=[a.task_config(arm,cache,4096) for arm in ('fixed_concurrency','memory_admission') for cache in ('private_warm','shared_readonly')]
 assert all(x==configs[0] for x in configs)
 assert [t[4] for t in configs[0]]==['A1','A2','B1','B2']
 assert [t[3] for t in configs[0]]==['A','A','B','B']
 assert all(t[2]==4096 for t in configs[0])
def test_worker_ids_are_distinct_for_same_patch():
 tasks=a.task_config('fixed_concurrency','shared_readonly',4096)
 assert len({t[4] for t in tasks})==4 and tasks[0][3]==tasks[1][3] and tasks[0][4]!=tasks[1][4]
def test_four_task_dispatch_uses_original_policy(monkeypatch):
 for arm,peak_expected in [('fixed_concurrency',4),('memory_admission',2)]:
  lock=threading.Lock();state={'active':0,'peak':0,'ids':[]}
  def fake(rep,task,arm,lim):
   with lock: state['active']+=1;state['peak']=max(state['peak'],state['active']);state['ids'].append(task[4])
   time.sleep(.08)
   with lock: state['active']-=1
   return {'exit_code':0,'elapsed_seconds':.08}
  monkeypatch.setattr(a.policy,'_run_one',fake)
  result=a.policy.dispatch(a.task_config(arm,'private_warm',4096),1,arm,4,8192,{'run_id':'mock'})
  assert len(result)==4 and state['peak']==peak_expected and set(state['ids'])=={'A1','A2','B1','B2'}
