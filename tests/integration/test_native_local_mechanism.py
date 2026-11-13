"""Actual moving-part contact IK and complete scalar interval, no home RRT."""
import os
from types import SimpleNamespace
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativeLocalMechanismTests(unittest.TestCase):
 def context(self,blocked=False):
  import mujoco
  obstacle='<geom name="blocker" type="box" pos=".2 .075 .15" size=".012 .012 .012"/>' if blocked else ''
  xml='<mujoco><option gravity="0 0 0"/><worldbody>'+obstacle+'''<body name="hand" pos="0 -.2 .4">
  <joint name="x" type="slide" axis="1 0 0" range="-1 1"/><joint name="y" type="slide" axis="0 1 0" range="-1 1"/><joint name="z" type="slide" axis="0 0 1" range="-1 1"/>
  <geom name="palm" size=".005" mass=".1"/><site name="eef" pos="0 0 .1"/>
  <body pos="0 .012 .1"><joint name="left" type="slide" axis="0 1 0" range="0 .04"/><geom name="pad_l" type="box" size=".008 .005 .008" mass=".1"/></body>
  <body pos="0 -.012 .1"><joint name="right" type="slide" axis="0 -1 0" range="0 .04"/><geom name="pad_r" type="box" size=".008 .005 .008" mass=".1"/></body></body>
  <body name="fixture" pos=".2 0 .15"><body name="moving"><joint name="mechanism" type="slide" axis="0 1 0" range="0 .2"/><geom name="handle" type="box" size=".015 .005 .008" mass=".1"/></body></body>
  </worldbody></mujoco>'''
  model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
  wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')});wrapper.geom_id2name=lambda index:model.geom(index).name;wrapper.joint_id2name=lambda index:model.joint(index).name
  gripper=SimpleNamespace(important_sites={'grip_site':'eef'},important_geoms={'left_fingerpad':['pad_l'],'right_fingerpad':['pad_r']},joints=['left','right'],root_body='hand')
  entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=data)),robots=[SimpleNamespace(gripper=gripper,robot_model=SimpleNamespace(joints=['x','y','z']))],_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={})
  context=SimpleNamespace(model=model,data=data,entry=entry,seed=7,bindings={'fixture':{'body_id':model.body('fixture').id}},semantic_parts={},profiles={'p':{'joint_ref':'mechanism','target_interval':[.14,.16]}})
  return context
 def run_case(self,blocked):
  from task_generator.local_mechanism import measure_local_mechanism
  from task_generator.native_candidates import measure_gripper_geometry
  from task_generator.native_protocol import default_protocol
  from unittest.mock import patch
  context=self.context(blocked);before=context.data.qpos.copy();velocity=context.data.qvel.copy();morphology=measure_gripper_geometry(context)
  with patch('task_generator.path_search.find_local_path',side_effect=AssertionError('no global path requirement')):
   result=measure_local_mechanism(context,{'id':'goal','subject':'fixture','profile_ref':'p'},{'joint_values':{'mechanism':[.15]}},parameters=default_protocol()['kinematics'],morphology=morphology,heartbeat=lambda:None)
  self.assertEqual(context.data.qpos.tolist(),before.tolist());self.assertEqual(context.data.qvel.tolist(),velocity.tolist());self.assertEqual(context.data.time,0.)
  self.assertEqual(result['source_key_poses']['status'],'pass');self.assertEqual(result['target_key_poses']['status'],'pass')
  self.assertTrue(result['source_key_poses']['contact']['contacts']);self.assertTrue(result['target_key_poses']['contact']['contacts'])
  self.assertFalse(result['full_solution_validated']);return result
 def test_actual_contact_endpoints_and_complete_clear_mechanism_interval(self):
  result=self.run_case(False);self.assertEqual(result['mechanism_sweep']['status'],'pass')
  self.assertEqual(result['mechanism_interval']['start']['joint_value'],0.)
  self.assertAlmostEqual(result['mechanism_interval']['end']['joint_value'],.15)
  self.assertGreater(result['mechanism_sweep']['samples_checked'],2)
 def test_obstacle_inside_requested_interval_is_unknown_without_hiding_endpoint_iks(self):
  result=self.run_case(True);self.assertEqual(result['mechanism_sweep']['status'],'unknown');self.assertIn('collision',result['mechanism_sweep']['reason'])
  self.assertTrue(result['mechanism_sweep']['collision_evidence']['violating_contacts'])
