import unittest,time,threading
import adaptive_admission as a

def snap(m=0,psi=0,oom=0):return {'memory_current_bytes':m,'memory_peak_bytes':m,'memory_pressure':{'some':{'total':psi}},'memory_events':{'oom':oom,'oom_kill':0}}
class TestAdaptive(unittest.TestCase):
 def test_unknown_default(self):
  results,log=a.dispatch([(0,1,2048,'Z','Z1')],{},lambda rep,t,arm,l:{'worker':t[4]}, {'abort_event':threading.Event(),'deadline_monotonic':time.monotonic()+5,'snapshot':lambda:snap()});self.assertEqual(results[0]['reservation_mb'],2048);self.assertEqual(log[0]['action'],'admit')
 def test_hysteresis(self):
  p,psi,oom,_=a.decide_pressure(snap(2200*1024**2),False,None,None,2432);self.assertTrue(p)
  p,psi,oom,_=a.decide_pressure(snap(1800*1024**2),p,psi,oom,2432);self.assertTrue(p)
  p,*_=a.decide_pressure(snap(1000*1024**2),p,psi,oom,2432);self.assertFalse(p)
 def test_missing_fails_closed(self):
  with self.assertRaises(RuntimeError):a.decide_pressure({},False,None,None,2432)
 def test_fifo_and_budget(self):
  tasks=[(i,1,2048,k,k+str(i)) for i,k in enumerate(['A','A','B','B'])];profile={'A':576,'B':1536}
  def work(rep,t,arm,lim):time.sleep(.1);return {'worker':t[4]}
  rows,log=a.dispatch(tasks,profile,work,{'abort_event':threading.Event(),'deadline_monotonic':time.monotonic()+6,'snapshot':lambda:snap()});admit=[x for x in log if x['action']=='admit'];self.assertEqual([x['worker'] for x in admit],['A0','A1','B2','B3']);self.assertTrue(all(x['active_reserved_mb']+x['reservation_mb']<=2304 for x in admit));self.assertEqual(len(rows),4)
if __name__=='__main__':unittest.main()
