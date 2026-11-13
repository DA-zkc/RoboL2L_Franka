"""Actual push contact-neighborhood sweeps; bounded force probes are separate."""
import os
from types import SimpleNamespace
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativeLocalPushApproachTests(unittest.TestCase):
 def context(self,blocked):
  import mujoco
  obstacle='<geom name="blocker" type="box" pos=".275 0 .2" size=".006 .03 .03"/>' if blocked else ''
  xml='<mujoco><option gravity="0 0 0"/><worldbody>'+obstacle+'''<body name="hand" pos="0 -.2 .4">
  <joint name="x" type="slide" axis="1 0 0" range="-1 1"/><joint name="y" type="slide" axis="0 1 0" range="-1 1"/><joint name="z" type="slide" axis="0 0 1" range="-1 1"/>
  <geom name="palm" size=".005" mass=".1"/><site name="eef" pos="0 0 .05"/>
  <body pos="0 .012 .05"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".005 .005 .005" mass=".1"/></body>
  <body pos="0 -.012 .05"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".005 .005 .005" mass=".1"/></body></body>
  <body name="payload" pos=".31 0 .2"><freejoint/><geom type="box" size=".005 .005 .005" mass=".1"/></body></worldbody></mujoco>'''
  model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
  wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
  gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
  return SimpleNamespace(model=model,data=data,seed=11,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[SimpleNamespace(gripper=gripper)]))
 def test_real_local_approach_and_blocked_midpoint_use_same_source_geometry_interval(self):
  from task_generator.native_push import _local_candidate_approach
  from task_generator.native_candidates import measure_gripper_geometry
  from task_generator.kinematics import find_pose_witness
  from task_generator.native_protocol import default_protocol
  from unittest.mock import patch
  for blocked in (False,True):
   with self.subTest(blocked=blocked):
    ctx=self.context(blocked);before=ctx.data.qpos.copy();params=default_protocol()['kinematics'];morphology=measure_gripper_geometry(ctx)
    pose={'position_m':[.3,0.,.2],'rotation':[[1,0,0],[0,1,0],[0,0,1]]};candidate={'pose':pose,'direction':[1.,0.,0.]}
    ik=find_pose_witness(ctx.model,ctx.data,0,[0,1,2],pose['position_m'],parameters=params,seed=11,target_rotation=pose['rotation'])
    self.assertEqual(ik['status'],'pass')
    with patch('task_generator.path_search.find_local_path',side_effect=AssertionError('global RRT is outside this local witness')):
     result=_local_candidate_approach(ctx,candidate,ik,morphology,0,[0,1,2],parameters=params,heartbeat=lambda:None)
    self.assertEqual(result['key_poses']['status'],'pass')
    self.assertEqual(result['local_path']['status'],'unknown' if blocked else 'pass')
    self.assertAlmostEqual(result['operation_interval']['source_basis']['required_distance_m'],morphology['approach_distance_m'])
    self.assertEqual(ctx.data.qpos.tolist(),before.tolist());self.assertEqual(ctx.data.time,0.)
    if blocked:self.assertIn('collision',result['local_path']['reason'])
