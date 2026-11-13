"""Local push entry routing; real controller physics remains a native test."""
import unittest
from unittest.mock import patch


class LocalPushContracts(unittest.TestCase):
 def test_local_mode_cancellation_precedes_native_import_or_scene_work(self):
  from task_generator.native_push import find_native_push_candidate
  def cancelled():raise ValueError('cancelled local push')
  with self.assertRaisesRegex(ValueError,'cancelled local push'):
   find_native_push_candidate(None,None,parameters={},protocol={},heartbeat=cancelled,local_only=True)
 def test_local_approach_uses_full_measured_source_geometry_distance(self):
  from task_generator.native_push import _local_candidate_approach
  candidate=dict(direction=[1.,0.,0.],pose={'position_m':[.3,.1,.2],'rotation':[[1,0,0],[0,1,0],[0,0,1]]})
  ik={'qpos':[0.,.1], 'iterations':9};morphology={'approach_distance_m':.12}
  with patch('task_generator.local_witness.measure_local_approach',return_value={'actual_local_measurement':True}) as measured:
   result=_local_candidate_approach(None,candidate,ik,morphology,0,[0],parameters={},heartbeat=lambda:None)
  self.assertEqual(result,{'actual_local_measurement':True})
  grasp=measured.call_args.args[1];self.assertEqual(grasp['approach_qpos'],ik['qpos'])
  self.assertAlmostEqual(grasp['candidate']['approach_pose']['position_m'][0],.18)
  self.assertEqual(grasp['candidate']['pose']['position_m'],candidate['pose']['position_m'])

class LocalPushEvidenceContracts(unittest.TestCase):
 def test_target_contact_keys_and_local_path_are_independent_of_process_failure(self):
  from types import SimpleNamespace
  from task_generator.local_push import measure_local_push
  interval={'kind':'local','source_basis':{'actual_geometry':True},'start':{'qpos':[0.]},'end':{'qpos':[.1]},'complete_required_interval':True}
  key=dict(status='pass',samples_checked=7);path=dict(status='pass',samples_checked=5)
  local=dict(key_poses=key,local_path=path,operation_interval=interval)
  source=dict(status='unknown',reason='actual_motion_not_observed',samples_checked=0,attempts=[{'local_approach':local,'candidate':{'pusher_geom':'pad'}}])
  context=SimpleNamespace(data=SimpleNamespace(qpos=[0.],time=0.))
  with patch('task_generator.local_push._source_probe',return_value=source),patch('task_generator.local_push._target_contact',return_value=local):
   result=measure_local_push(context,{}, {},parameters={},morphology={},protocol={'duration_s':.2},heartbeat=lambda:None)
  self.assertEqual(result['source_key_poses']['status'],'pass');self.assertEqual(result['target_key_poses']['status'],'pass')
  self.assertEqual(result['local_path']['status'],'pass');self.assertEqual(result['push_process']['status'],'unknown')
  self.assertFalse(result['full_solution_validated'])
