"""Actual source approach poses add checked corridors before the full original search."""
import unittest
from types import SimpleNamespace
import os
P=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,sweep_translation_step_m=.005,sweep_rotation_step_rad=.03,sweep_joint_step=.02,max_penetration_m=.003)
@unittest.skipUnless(os.environ.get("RUN_MUJOCO_TESTS")=="1","requires native MuJoCo runtime")
class SourceApproachCorridorTests(unittest.TestCase):
 def setUp(self):
  import numpy as np
  import mujoco
  from task_generator.target_continuation import measure_source_approach
  self.np=np;self.mj=mujoco;self.measure=measure_source_approach
 def scene(self,obstacle='0.1 0 0'):
  m=self.mj.MjModel.from_xml_string('<mujoco><worldbody><geom name="obstacle" type="box" pos="'+obstacle+'" size=".03 .04 .02"/><body><joint name="x" type="slide" axis="1 0 0" range="-.5 .5"/><joint name="y" type="slide" axis="0 1 0" range="-.5 .5"/><joint name="z" type="slide" axis="0 0 1" range="-.5 .5"/><geom size=".005"/><site name="eef"/><body><joint name="finger" type="slide" axis="0 1 0" range="0 .04"/><geom size=".003"/></body></body></worldbody></mujoco>');d=self.mj.MjData(m);self.mj.mj_forward(m,d)
  w=SimpleNamespace(joint_name2id=lambda n:m.joint(n).id)
  c=SimpleNamespace(model=m,data=d,seed=1004,entry=SimpleNamespace(sim=SimpleNamespace(model=w),robots=[SimpleNamespace(gripper=SimpleNamespace(joints=['finger']))]))
  g=dict(approach_qpos=[.2,0,0,.02],candidate=dict(approach_pose=dict(position_m=[.2,0,.1]),pose=dict(position_m=[.2,0,0])))
  return c,d,g
 def test_checked_corridor_prioritized_exact_endpoint_and_opening_preserved(self):
  c,d,g=self.scene();saved=d.qpos.copy();qvel=d.qvel.copy()
  r=self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=lambda:None)
  self.assertEqual(r['status'],'pass');self.assertEqual(r['reason'],'native_checked_source_approach_corridor')
  self.np.testing.assert_array_equal(r['qpos'],g['approach_qpos']);self.np.testing.assert_array_equal(d.qpos,saved);self.np.testing.assert_array_equal(d.qvel,qvel)
  self.assertEqual(r['aperture']['status'],'pass');self.assertGreater(len(r['corridor']['checks']),0)
  self.assertTrue(all(row[k]['status']=='pass' for row in r['corridor']['checks'] for k in ('ik','outward','execution')))
  self.assertTrue(all(row['qpos'][3]==.02 for row in r['segments']))
 def test_blocked_contact_endpoint_remains_unknown(self):
  c,d,g=self.scene('0.2 0 0');saved=d.qpos.copy();r=self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=lambda:None)
  self.assertEqual(r['status'],'unknown');self.np.testing.assert_array_equal(d.qpos,saved)
 def test_absent_pregrasp_preserves_original_fallback(self):
  c,d,g=self.scene();g['candidate']={};r=self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=lambda:None)
  self.assertEqual(r['status'],'pass');self.assertNotEqual(r['reason'],'native_checked_source_approach_corridor')
 def test_unusable_new_hint_retains_original_path(self):
  for position in ([.2,0,0],[float('nan'),0,0],None):
   c,d,g=self.scene();g['candidate']['approach_pose']['position_m']=position
   r=self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=lambda:None)
   self.assertEqual(r['status'],'pass');self.assertIn('source_corridor_attempt',r);self.assertEqual(r['source_corridor_attempt']['reason'],'unusable_source_approach_hint')
 def test_reports_all_new_sweep_work_including_fallback(self):
  import task_generator.kinematics as module
  import task_generator.path_search as paths
  from unittest.mock import patch
  for obstacle in ('0.1 0 0','0.2 0 0'):
   c,d,g=self.scene(obstacle);calls=[];original=module.check_local_sweep;find=paths.find_local_path;inside_path=False
   def measured_path(*args,**kwargs):
    nonlocal inside_path
    inside_path=True
    try:return find(*args,**kwargs)
    finally:inside_path=False
   def counted(*args,**kwargs):
    result=original(*args,**kwargs)
    if args[3]!=[3] and not inside_path:calls.append(result['samples_checked'])
    return result
   with patch.object(module,'check_local_sweep',side_effect=counted),patch.object(paths,'find_local_path',side_effect=measured_path):
    r=self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=lambda:None)
   added=r.get('source_corridor_attempt',r.get('corridor',{}))
   inner=added.get('connection',{}).get('samples_checked',0)
   if r['reason']!='native_checked_source_approach_corridor':
    self.assertIn('fallback_measurement',r);inner+=r['fallback_measurement']['samples_checked']
   self.assertEqual(r['samples_checked'],sum(calls)+inner)
 def test_cancelled_lease_prevents_any_native_sweep(self):
  import task_generator.kinematics as module
  from unittest.mock import patch
  c,d,g=self.scene()
  def cancelled():raise RuntimeError('cancelled lease')
  with patch.object(module,'check_local_sweep',side_effect=AssertionError('native edge after cancellation')):
   with self.assertRaisesRegex(RuntimeError,'cancelled lease'):
    self.measure(c,d,0,[0,1,2],g,parameters=P,heartbeat=cancelled)
if __name__=='__main__':unittest.main(verbosity=2)
