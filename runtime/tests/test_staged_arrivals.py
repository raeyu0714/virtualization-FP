import unittest,time,threading
import adaptive_admission as on,adaptive_reservation_only as off,staged_arrivals

def snapshot(m=0):return {'memory_current_bytes':m,'memory_peak_bytes':m,'memory_pressure':{'some':{'total':0}},'memory_events':{'oom':0,'oom_kill':0}}
class Staged(unittest.TestCase):
 def run_case(self,ctrl,pressure=False):
  start=time.monotonic();tasks=[(i,1,2048,'A',f'A{i+1}') for i in range(4)];done=[]
  def snap():return snapshot(2200*1024**2 if pressure and time.monotonic()-start<.7 else 0)
  def work(rep,t,arm,lim):time.sleep(.5);done.append(t[4]);return {'worker':t[4]}
  rows,log=staged_arrivals.wrap(ctrl,.2).dispatch(tasks,{'A':576},work,{'abort_event':threading.Event(),'deadline_monotonic':time.monotonic()+6,'snapshot':snap});return rows,log,done
 def test_arrivals_and_fifo_and_budget_both_modes(self):
  for ctrl in (on,off):
   rows,log,done=self.run_case(ctrl);self.assertEqual(len(rows),4);self.assertEqual([x['worker'] for x in log if x['action']=='arrival'],['A1','A2','A3','A4']);self.assertEqual([x['offset_seconds'] for x in log if x['action']=='arrival'],[0,0,.2,.2]);self.assertEqual([x['worker'] for x in log if x['action']=='admit'],['A1','A2','A3','A4']);self.assertTrue(all(x['active_reserved_mb']+x['reservation_mb']<=2304 for x in log if x['action']=='admit'))
 def test_feedback_blocks_then_resumes(self):
  rows,log,_=self.run_case(on,True);self.assertTrue(any(x['action']=='wait' and x['reason']=='high_current_or_psi_or_new_oom' for x in log));self.assertEqual(len(rows),4);a=[x for x in log if x['action']=='admit'];self.assertGreater(a[0]['unix'],next(x['unix'] for x in log if x['action']=='wait'))
 def test_feedback_off_does_not_block(self):
  rows,log,_=self.run_case(off,True);self.assertEqual(len(rows),4);self.assertFalse(any(x['reason']=='high_current_or_psi_or_new_oom' for x in log));self.assertEqual(next(x for x in log if x['action']=='admit')['worker'],'A1')
if __name__=='__main__':unittest.main()
