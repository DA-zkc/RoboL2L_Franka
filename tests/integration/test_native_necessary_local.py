"""Real local motion scope: complete geometry, independent IK, no global RRT."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NecessaryLocalWitnessTests(unittest.TestCase):
    def setUp(self):
        import mujoco,numpy as np
        self.mj=mujoco;self.np=np
        self.p=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.005,sweep_rotation_step_rad=.03,sweep_joint_step=.03)

    def robot_scene(self,blocked=False):
        obstacle='<geom type="sphere" size=".02" pos=".1 0 0"/>' if blocked else ''
        m=self.mj.MjModel.from_xml_string('<mujoco><option gravity="0 0 0"/><worldbody>'+obstacle+'<body><joint type="slide" axis="1 0 0" range="-1 1"/><joint type="slide" axis="0 1 0" range="-1 1"/><joint type="slide" axis="0 0 1" range="-1 1"/><geom size=".005"/><site/></body></worldbody></mujoco>')
        d=self.mj.MjData(m);self.mj.mj_forward(m,d)
        ctx=SimpleNamespace(model=m,data=d,seed=7)
        grasp=dict(status='pass',approach_qpos=[.2,0,0],candidate=dict(pose=dict(position_m=[.2,0,0]),approach_pose=dict(position_m=[0,0,0])),approach_ik=dict(status='pass',iterations=1))
        return ctx,grasp

    def test_local_robot_segment_has_full_source_range_without_global_search(self):
        from task_generator.local_witness import measure_local_approach
        c,g=self.robot_scene();before=c.data.qpos.copy()
        with patch('task_generator.path_search.find_local_path',side_effect=AssertionError('global route is outside local claim')):
            r=measure_local_approach(c,g,0,[0,1,2],parameters=self.p,heartbeat=lambda:None)
        self.assertEqual(r['key_poses']['status'],'pass');self.assertEqual(r['local_path']['status'],'pass')
        self.assertTrue(r['operation_interval']['complete_required_interval'])
        self.assertGreater(r['local_path']['samples_checked'],2)
        self.assertGreater(r['operation_interval']['source_basis']['distance_m'],.19)
        self.np.testing.assert_array_equal(c.data.qpos,before)

    def test_clear_critical_poses_do_not_claim_blocked_local_segment_passed(self):
        from task_generator.local_witness import measure_local_approach
        c,g=self.robot_scene(True);r=measure_local_approach(c,g,0,[0,1,2],parameters=self.p,heartbeat=lambda:None)
        # Continuation stops at the obstacle; the far endpoint was not checked.
        self.assertEqual(r['key_poses']['status'],'unknown')
        self.assertFalse(r['operation_interval']['complete_required_interval'])
        self.assertEqual(r['local_path']['status'],'unknown')
        self.assertIn('collision',r['local_path']['reason'])

    def payload_scene(self):
        m=self.mj.MjModel.from_xml_string('<mujoco><worldbody><geom name="table" type="box" size="1 1 .05" pos="0 0 -.05"/><body name="payload" pos="0 0 .02"><freejoint name="payload_joint"/><geom name="payload_geom" type="box" size=".02 .02 .02" mass=".1"/></body></worldbody></mujoco>');d=self.mj.MjData(m);self.mj.mj_forward(m,d)
        c=SimpleNamespace(model=m,data=d,seed=7,bindings={'payload':dict(body_id=1,joint_ids=[0],geom_ids={'payload_geom':1})},profiles={'support':dict(support_margin_m=0)})
        condition=dict(id='placed',predicate='on_released',subject='payload',target='table',profile_ref='support')
        record=dict(kind='support',entity='table',frame=dict(position_m=[0,0,0],rotation=self.np.eye(3).tolist()),dimensions=dict(half_extents_m=[1,1]),native_refs=dict(geoms=['table']),certificate=dict(kind='actual_box_face'),source_refs=[dict(path='/actual/model',sha256='0'*64)])
        return c,condition,record

    def test_support_interval_clears_actual_whole_payload_not_epsilon(self):
        from task_generator.local_witness import functional_intervals
        c,condition,record=self.payload_scene();r=functional_intervals(c,condition,c.data,dict(records=[record]),dict(approach_distance_m=.08),parameters=self.p)
        self.assertEqual(r['status'],'pass');self.assertEqual(len(r['candidates']),1)
        a=r['candidates'][0];self.assertGreaterEqual(a['distance_m'],.08)
        self.assertGreater(a['start_qpos'][2]-.02,.079)
        self.assertEqual(a['end_qpos'],c.data.qpos.tolist())
        self.assertEqual(a['source_basis']['record']['kind'],'support')

    def test_payload_sweep_checks_middle_collision_and_preserves_all_background(self):
        from task_generator.local_witness import functional_intervals,check_payload_interval
        for blocked in (False,True):
            with self.subTest(blocked=blocked):
                c,condition,record=self.payload_scene()
                if blocked:
                    xml='<mujoco><worldbody><geom name="table" type="box" size="1 1 .05" pos="0 0 -.05"/><body name="payload" pos="0 0 .02"><freejoint name="payload_joint"/><geom name="payload_geom" type="box" size=".02 .02 .02" mass=".1"/></body><geom name="blocker" type="sphere" size=".005" pos="0 0 .065"/></worldbody></mujoco>'
                    c.model=self.mj.MjModel.from_xml_string(xml);c.data=self.mj.MjData(c.model);self.mj.mj_forward(c.model,c.data)
                before=c.data.qpos.copy();interval=functional_intervals(c,condition,c.data,dict(records=[record]),dict(approach_distance_m=.08),parameters=self.p)['candidates'][0]
                result=check_payload_interval(c,interval,parameters=self.p,heartbeat=lambda:None)
                self.assertEqual(result['status'],'unknown' if blocked else 'pass')
                self.assertGreater(result['samples_checked'],1)
                self.assertTrue(result['operation_interval']['complete_required_interval'])
                self.np.testing.assert_array_equal(c.data.qpos,before)

    def test_missing_or_nonfinite_functional_basis_is_unknown(self):
        from task_generator.local_witness import functional_intervals
        c,condition,record=self.payload_scene()
        self.assertEqual(functional_intervals(c,condition,c.data,dict(records=[]),dict(approach_distance_m=.08),parameters=self.p)['status'],'unknown')
        record['frame']['rotation'][2][2]=float('nan')
        self.assertEqual(functional_intervals(c,condition,c.data,dict(records=[record]),dict(approach_distance_m=.08),parameters=self.p)['status'],'unknown')

    def test_bore_interval_uses_full_shaft_and_wall_geometry_in_both_directions(self):
        from task_generator.local_witness import functional_intervals
        c,condition,_=self.payload_scene();condition=dict(condition,predicate='threaded')
        records=[dict(kind='bore',entity='ring',frame=dict(position_m=[0,0,0],rotation=self.np.eye(3).tolist()),dimensions=dict(half_thickness_m=.01),certificate=dict(geometry_tolerance_m=1e-8)),dict(kind='shaft',entity='payload',frame=dict(position_m=[0,0,.02],rotation=self.np.eye(3).tolist()),dimensions=dict(half_length_m=.1))]
        r=functional_intervals(c,condition,c.data,dict(records=records),dict(approach_distance_m=.08),parameters=self.p)
        self.assertEqual(r['status'],'pass');self.assertEqual(len(r['candidates']),2)
        distances={a['sign']:a['distance_m'] for a in r['candidates']}
        self.assertAlmostEqual(distances[1],.09+1e-8)
        self.assertAlmostEqual(distances[-1],.13+1e-8)
        # The complete shaft must lie beyond the corresponding bore face.
        self.assertGreaterEqual(.02+distances[1]-.1,.01)
        self.assertLessEqual(.02-distances[-1]+.1,-.01)
        self.assertEqual({a['sign'] for a in r['candidates']},{-1,1})

    def test_attached_local_interval_checks_actual_contact_and_middle_payload_collision(self):
        from task_generator.local_witness import measure_attached_local
        for blocked in (False,True):
            with self.subTest(blocked=blocked):
                block='<geom type="box" size=".02 .02 .02" pos=".25 0 .1"/>' if blocked else ''
                m=self.mj.MjModel.from_xml_string('<mujoco><option gravity="0 0 0"/><worldbody>'+block+'<body name="hand"><joint name="arm" type="slide" axis="1 0 0" range="-1 1"/><geom name="left" type="box" pos="0 .025 .1" size=".02 .005 .02" mass=".1"/><geom name="right" type="box" pos="0 -.025 .1" size=".02 .005 .02" mass=".1"/><site name="eef"/></body><body name="payload" pos="0 0 .1"><freejoint name="payload_joint"/><geom name="object" type="box" size=".02 .020001 .02" mass=".1"/><geom name="visual" type="sphere" size=".001" pos="0 0 .3" mass="0" contype="0" conaffinity="0"/></body></worldbody></mujoco>')
                d=self.mj.MjData(m);self.mj.mj_forward(m,d);before=d.qpos.copy()
                wrapper=SimpleNamespace(**{k+'_name2id':(lambda n,k=k:self.mj.mj_name2id(m,getattr(self.mj.mjtObj,'mjOBJ_'+k.upper()),n)) for k in ('body','joint','geom','site')})
                robot=SimpleNamespace(robot_model=SimpleNamespace(joints=['arm']),gripper=SimpleNamespace(root_body='hand'))
                c=SimpleNamespace(model=m,data=d,seed=7,entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper),robots=[robot]),bindings={'payload':dict(body_id=m.body('payload').id,joint_ids=[1],geom_ids={'object':m.geom('object').id,'visual':m.geom('visual').id})})
                start=d.qpos.copy();start[1]+=.5
                basis=dict(required_start_position_m=[.5,0,.1],required_end_position_m=[0,0,.1],required_distance_m=.5,axis_world=[-1,0,0],reference_point='payload_body',actual_native_geom_ids=[int(m.geom('object').id)])
                interval=dict(kind='functional_axial_operation',joint_id=1,start_qpos=start.tolist(),end_qpos=d.qpos.tolist(),source_basis=basis)
                g=dict(status='pass',qpos=d.qpos.tolist(),approach_ik=dict(status='pass',iterations=1))
                morphology=dict(site_name='eef',pad_geom_groups=[['left'],['right']])
                r=measure_attached_local(c,g,interval,morphology,parameters=self.p,heartbeat=lambda:None)
                self.assertEqual(r['key_poses']['status'],'pass')
                self.assertEqual(r['object_sweep']['status'],'unknown' if blocked else 'pass')
                self.assertGreater(r['object_sweep']['samples_checked'],1)
                self.assertEqual(r['object_sweep']['attachment']['object_geom_ids'],[int(m.geom('object').id)])
                self.np.testing.assert_array_equal(d.qpos,before)

    def test_direct_target_hold_uses_actual_support_and_goal_at_every_physics_sample(self):
        from task_generator.local_collector import measure_target_hold
        from task_generator.native_protocol import default_protocol
        for supported in (True,False):
            with self.subTest(supported=supported):
                c,condition,_=self.payload_scene();m=c.model;d=c.data
                # A valid positive begins in actual support contact, not an
                # exact tangent with no MuJoCo contact until the first fall.
                d.qpos[2]-=1e-6;self.mj.mj_forward(m,d)
                if not supported:m.geom_pos[0,0]=2.;self.mj.mj_forward(m,d)
                wrapper=SimpleNamespace(joint_name2id=lambda n:m.joint(n).id)
                env=SimpleNamespace(sim=SimpleNamespace(model=wrapper,data=SimpleNamespace(_data=d)),robots=[SimpleNamespace(controller=None,gripper=SimpleNamespace(joints=[]))],action_dim=1,control_timestep=.05,_tg_bridge={},_tg_stack={},_tg_push={},_tg_leaf_candidates={},_pre_action=lambda command,policy_step:None)
                def observe():
                    self.assertAlmostEqual(float(d.xpos[1,2]),float(d.qpos[2]),places=12)
                    contact=any({int(x.geom1),int(x.geom2)}=={0,1} and float(x.dist)<=.001 for x in d.contact[:d.ncon])
                    env._tg_leaf_candidates['placed']=bool(contact)
                    return {'condition_values':{'placed':bool(contact)}}
                env.observe_generated_goal=observe;env.get_object=lambda name:SimpleNamespace(contact_geoms=['payload_geom'])
                env._check_grasp=lambda gripper,geoms:False;env.check_contact=lambda gripper,obj:False
                c.entry=env;c.config={'definition':{'goal':{'conditions':[condition],'mode':'simultaneous_terminal'}}};c.profile={'max_local_probe_duration_s':1.}
                protocol=default_protocol();physics=dict(protocol['physics'],profile_ref='test',workspace_bounds_m=[[-3,-3,-3],[3,3,3]])
                target=dict(status='pass',joint_values={'payload_joint':d.qpos.tolist()})
                saved=d.qpos.copy()
                with patch('task_generator.native_auto.stage_hold_action',return_value=[0.]):
                    r=measure_target_hold(c,target,[condition],dict(open_joint_values={}),physics=physics,search=protocol['automatic_search'],heartbeat=lambda:None)
                from task_generator.physics import judge_native,judge_stability_samples
                details=dict(physics_failures=[x['check_id'] for row in r['probe']['rows'] for x in judge_native(row['physics'],physics) if x['status']!='pass'],goal_misses=sum(not all(row['observation']['candidate_values'].values()) for row in r['probe']['rows']),stability=judge_stability_samples(r['stability_samples'],protocol['automatic_search']['target_stability']))
                self.assertEqual(r['status'],'pass' if supported else 'unknown',str(details))
                self.assertGreater(r['samples_checked'],1)
                self.assertTrue(all('goal' in row['observation'] for row in r['probe']['rows']))
                self.np.testing.assert_array_equal(d.qpos,saved)

    def test_moving_bore_exit_uses_actual_relative_shaft_position(self):
        from task_generator.local_witness import functional_intervals
        c,condition,_=self.payload_scene();condition=dict(condition,predicate='hung')
        records=[dict(kind='bore',entity='payload',frame=dict(position_m=[0,0,.02],rotation=self.np.eye(3).tolist()),dimensions=dict(half_thickness_m=.01),certificate=dict(geometry_tolerance_m=1e-8)),dict(kind='shaft',entity='fixture',frame=dict(position_m=[0,0,.05],rotation=self.np.eye(3).tolist()),dimensions=dict(half_length_m=.1))]
        r=functional_intervals(c,condition,c.data,dict(records=records),dict(approach_distance_m=.08),parameters=self.p)
        self.assertEqual(r['status'],'pass')
        distances={a['sign']:a['distance_m'] for a in r['candidates']}
        self.assertAlmostEqual(distances[1],.14+1e-8);self.assertAlmostEqual(distances[-1],.08+1e-8)

    def test_released_hold_preserves_actual_aperture_and_original_formatter(self):
        from tests.integration.test_native_release import NativeReleaseTests
        from task_generator.local_collector import measure_target_hold
        fixture=NativeReleaseTests();context,target,physics,limits=fixture.fixture()
        model=context.model;env=context.entry;gripper=env.robots[0].gripper
        condition=dict(id='placed',predicate='on_released',subject='object',profile_ref='goal')
        context.config={'definition':{'goal':{'conditions':[condition],'mode':'simultaneous_terminal'}}}
        root=int(env.sim.model.body_name2id(gripper.root_body));bodies={root}
        for body in range(root+1,model.nbody):
            if int(model.body_parentid[body]) in bodies:bodies.add(body)
        hand={g for g in range(model.ngeom) if int(model.geom_bodyid[g]) in bodies};payload=int(env.sim.model.geom_name2id('payload_geom'))
        def touched(*args):return any(payload in (int(c.geom1),int(c.geom2)) and bool(hand.intersection((int(c.geom1),int(c.geom2)))) for c in env.sim.data._data.contact[:env.sim.data._data.ncon])
        env.get_object=lambda name:SimpleNamespace(contact_geoms=['payload_geom']);env._check_grasp=touched;env.check_contact=touched
        original=context.data.qpos[:2].copy();latent=gripper.current_action.copy()
        morphology=dict(open_joint_values={gripper.joints[0]:[.05],gripper.joints[1]:[-.05]})
        result=measure_target_hold(context,target,[condition],morphology,physics=physics,search=dict(target_stability=limits),heartbeat=lambda:None)
        self.assertEqual(result['status'],'pass')
        self.np.testing.assert_array_equal(result['probe']['initial_qpos'][:2],original)
        self.assertTrue(all(r['physics']['max_prismatic_violation_m']<=physics['max_prismatic_violation_m'] for r in result['probe']['rows']))
        self.np.testing.assert_array_equal(gripper.current_action,latent)
