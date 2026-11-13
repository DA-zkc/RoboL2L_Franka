"""Public scalar-mechanism routing and independent evidence boundaries."""
from types import SimpleNamespace
from unittest.mock import patch
import unittest


class LocalMechanismContracts(unittest.TestCase):
 def test_critical_contact_poses_do_not_require_full_actuation_path_success(self):
  from task_generator.local_mechanism import measure_local_mechanism
  calls=[]
  def contact(*args,**kwargs):
   calls.append(kwargs.get('joint_values'))
   return dict(key_poses=dict(status='pass',samples_checked=11),reference_qpos=[0.],operation_interval={'kind':'actual_contact_configuration'})
  sweep=dict(status='unknown',reason='candidate_mechanism_sweep_collision',samples_checked=4)
  with patch('task_generator.local_mechanism._contact_configuration',side_effect=contact),patch('task_generator.local_mechanism._full_requested_sweep',return_value=(sweep,{'kind':'joint_sweep'})):
   result=measure_local_mechanism(SimpleNamespace(),{'id':'g'},{'joint_values':{'hinge':[.3]}},parameters={},morphology={},heartbeat=lambda:None)
  self.assertEqual(result['source_key_poses']['status'],'pass');self.assertEqual(result['target_key_poses']['status'],'pass')
  self.assertEqual(result['mechanism_sweep']['status'],'unknown');self.assertEqual(calls,[None,{'hinge':[.3]}])
  self.assertFalse(result['full_solution_validated'])
 def test_cancelled_lease_starts_no_native_work(self):
  from task_generator.local_mechanism import measure_local_mechanism
  def cancelled():raise ValueError('cancelled')
  with patch('task_generator.local_mechanism._contact_configuration',side_effect=AssertionError('native work after cancellation')):
   with self.assertRaisesRegex(ValueError,'cancelled'):measure_local_mechanism(None,None,None,parameters={},morphology={},heartbeat=cancelled)
