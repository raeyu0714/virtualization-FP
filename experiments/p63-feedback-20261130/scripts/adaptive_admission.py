"""FIFO reservation scheduler with parent pressure hysteresis, fail-closed telemetry."""
import concurrent.futures,threading,time

def decide_pressure(snapshot, paused, previous_psi, previous_oom, budget_mb):
    if not isinstance(snapshot,dict): raise RuntimeError('parent telemetry unavailable')
    current=snapshot.get('memory_current_bytes'); peak=snapshot.get('memory_peak_bytes'); pressure=snapshot.get('memory_pressure',{}).get('some',{}).get('total'); events=snapshot.get('memory_events',{}); oom=events.get('oom'); kill=events.get('oom_kill')
    if any(not isinstance(x,int) for x in (current,peak,pressure,oom,kill)): raise RuntimeError('parent telemetry incomplete')
    delta_psi=max(0,pressure-previous_psi) if previous_psi is not None else 0
    new_oom=(oom,kill)!=previous_oom if previous_oom is not None else bool(oom or kill)
    if new_oom or current>=budget_mb*1024**2*.85 or delta_psi>=100000: return True,pressure,(oom,kill),'high_current_or_psi_or_new_oom'
    if paused and (current>budget_mb*1024**2*.70 or delta_psi>20000): return True,pressure,(oom,kill),'hysteresis_hold'
    return False,pressure,(oom,kill),'pressure_below_resume' if paused else 'pressure_normal'

def dispatch(tasks,profile,worker,limits,budget_mb=2432,headroom_mb=128,concurrency=4):
    pending=list(tasks); queued={t[0]:time.time() for t in tasks};active={};rows=[];decisions=[];abort=limits['abort_event'];runtime={'abort_event':abort}; paused=False;psi=None;oom=None
    def log(action,task,reason,reserved,**kw):decisions.append({'unix':time.time(),'action':action,'worker':task[4] if task else None,'reason':reason,'active_reserved_mb':reserved,'budget_mb':budget_mb,'headroom_mb':headroom_mb,**kw})
    def run(t,at):
        lim=dict(limits,runtime=runtime,queued_at_unix=at);return worker(0,t,'adaptive_admission',lim)
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        while pending or active:
            if abort.is_set() or time.monotonic()>=limits['deadline_monotonic']:
                abort.set();log('reject',pending[0] if pending else None,'abort_or_deadline',sum(x[1] for x in active.values()));break
            snapshot=limits['snapshot']();paused,psi,oom,why=decide_pressure(snapshot,paused,psi,oom,budget_mb);reserved=sum(x[1] for x in active.values())
            if pending:
                t=pending[0];need=profile.get(t[3],2048)
                if need<=0 or need>budget_mb: raise ValueError('invalid reservation')
                if paused:log('wait',t,why,reserved,reservation_mb=need,telemetry=snapshot)
                elif len(active)>=concurrency:log('wait',t,'concurrency_limit',reserved,reservation_mb=need)
                elif reserved+need>budget_mb-headroom_mb:log('wait',t,'reservation_budget_fifo',reserved,reservation_mb=need)
                else:
                    pending.pop(0);log('admit',t,'fifo_budget_and_pressure_ok',reserved,reservation_mb=need,telemetry=snapshot);f=pool.submit(run,t,queued[t[0]]);active[f]=(t,need);continue
            if active:
                done,_=concurrent.futures.wait(active,timeout=.25,return_when=concurrent.futures.FIRST_COMPLETED)
                for f in done:
                    t,need=active.pop(f);r=f.result();r['reservation_mb']=need;rows.append(r);log('release',t,'worker_finished',sum(x[1] for x in active.values()),reservation_mb=need)
            else:time.sleep(.25)
    return sorted(rows,key=lambda r:r['worker']),decisions
