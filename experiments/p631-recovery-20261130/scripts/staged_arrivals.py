"""P6.3.1 adapter: preserve P6.3 admission decisions, add fixed arrivals."""
import concurrent.futures,threading,time
from types import SimpleNamespace

def wrap(controller,delay):
 def dispatch(tasks,profile,worker,limits,budget_mb=2432,headroom_mb=128,concurrency=4):
  pending=[]; future=list(tasks);arrivals={t[0]:(0 if i<2 else delay) for i,t in enumerate(tasks)};start=time.monotonic();epoch=time.time();active={};rows=[];decisions=[];abort=limits['abort_event'];runtime={'abort_event':abort};paused=False;psi=None;oom=None
  def log(action,task,reason,reserved,**kw):decisions.append({'unix':time.time(),'action':action,'worker':task[4] if task else None,'reason':reason,'active_reserved_mb':reserved,'budget_mb':budget_mb,'headroom_mb':headroom_mb,**kw})
  def run(t,at):return worker(0,t,'adaptive_admission',dict(limits,runtime=runtime,queued_at_unix=at))
  with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
   while future or pending or active:
    if abort.is_set() or time.monotonic()>=limits['deadline_monotonic']:
     abort.set();log('reject',pending[0] if pending else None,'abort_or_deadline',sum(x[1] for x in active.values()));break
    elapsed=time.monotonic()-start
    while future and arrivals[future[0][0]]<=elapsed:
     t=future.pop(0);pending.append(t);log('arrival',t,'fixed_arrival',sum(x[1] for x in active.values()),offset_seconds=arrivals[t[0]])
    snapshot=limits['snapshot']()
    if controller.__name__=='adaptive_admission':paused,psi,oom,why=controller.decide_pressure(snapshot,paused,psi,oom,budget_mb)
    else:paused=False;why='feedback_disabled'
    reserved=sum(x[1] for x in active.values())
    if pending:
     t=pending[0];need=profile.get(t[3],2048)
     if need<=0 or need>budget_mb:raise ValueError('invalid reservation')
     if paused:log('wait',t,why,reserved,reservation_mb=need,telemetry=snapshot)
     elif len(active)>=concurrency:log('wait',t,'concurrency_limit',reserved,reservation_mb=need)
     elif reserved+need>budget_mb-headroom_mb:log('wait',t,'reservation_budget_fifo',reserved,reservation_mb=need)
     else:
      pending.pop(0);log('admit',t,'fifo_budget_and_pressure_ok',reserved,reservation_mb=need,telemetry=snapshot);f=pool.submit(run,t,epoch+arrivals[t[0]]);active[f]=(t,need);continue
    if active:
     done,_=concurrent.futures.wait(active,timeout=.25,return_when=concurrent.futures.FIRST_COMPLETED)
     for f in done:
      t,need=active.pop(f);r=f.result();r['reservation_mb']=need;rows.append(r);log('release',t,'worker_finished',sum(x[1] for x in active.values()),reservation_mb=need)
    else:time.sleep(.25)
  return sorted(rows,key=lambda r:r['worker']),decisions
 return SimpleNamespace(dispatch=dispatch)
