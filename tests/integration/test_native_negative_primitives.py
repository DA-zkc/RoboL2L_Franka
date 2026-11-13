import os
import unittest
from types import SimpleNamespace


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires locked native runtime')
class NativeNegativePrimitiveTests(unittest.TestCase):
    def context(self):
        import mujoco
        model=mujoco.MjModel.from_xml_string('<mujoco><compiler angle="radian"/><worldbody><geom name="table" type="box" pos="0 0 -.05" size="1 1 .05"/><body name="object" pos="0 0 .019"><freejoint name="free"/><geom name="object_geom" type="box" size=".02 .02 .02" mass=".1"/></body><body name="fixture" pos=".4 0 .05"><body name="moving"><site name="eef"/><joint name="hinge" axis="0 0 1" range="-1 1"/><geom name="moving_geom" type="box" size=".03 .03 .03" mass=".1"/></body></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        wrapper=SimpleNamespace(**{kind+'_name2id':(lambda name,k=kind:mujoco.mj_name2id(model,getattr(mujoco.mjtObj,'mjOBJ_'+k.upper()),name)) for kind in ('site','geom','body','joint')})
        body=wrapper.body_name2id('object');j=wrapper.joint_name2id('free');fixture=wrapper.body_name2id('fixture');hinge=wrapper.joint_name2id('hinge')
        bindings={'object':{'body_id':body,'joint_ids':[j],'joint_names':['free'],'geom_ids':{'object_geom':wrapper.geom_name2id('object_geom')}},'fixture':{'body_id':fixture,'joint_ids':[hinge],'joint_names':['hinge'],'geom_ids':{'moving_geom':wrapper.geom_name2id('moving_geom')}}}
        entry=SimpleNamespace(sim=SimpleNamespace(model=wrapper))
        from runtime_plugins.tg_generated_env.initialization import observe_workspace_support
        entry.observe_generated_initial_relations=lambda:[{'relation':'on','satisfied':observe_workspace_support(model,data,set(bindings['object']['geom_ids'].values()),wrapper.geom_name2id('table'))}]
        return SimpleNamespace(model=model,data=data,bindings=bindings,entry=entry,profile={'id':'v','physics':{'workspace_bounds_m':[[-2,-2,-2],[2,2,2]]}},adapter=SimpleNamespace(_raw_observation={}),profiles={'p':{'joint_ref':'hinge','joint_type':'hinge','target_interval':[.2,.4],'mechanism':'door'}},config={'definition':{'goal':{'conditions':[{'id':'joint_goal','subject':'fixture','profile_ref':'p'}]}}})

    def test_scene_translation_preserves_actual_relative_source_geometry(self):
        from task_generator.native_negative import translate_source_scene
        context=self.context();before=context.data.xpos.copy()
        translate_source_scene(context,[5,0,0])
        self.assertAlmostEqual(context.data.xpos[1][0]-before[1][0],5)
        self.assertAlmostEqual(context.data.xpos[2][0]-before[2][0],5)
        self.assertEqual(context.data.xpos[0].tolist(),before[0].tolist())

    def test_initial_relation_fault_is_detected_by_actual_contact_observer(self):
        from task_generator.native_negative import measure_seed_negative
        context=self.context();self.assertTrue(context.entry.observe_generated_initial_relations()[0]['satisfied'])
        checks,raw=measure_seed_negative(context,{'kind':'initial_relation_displaced','entity':'object','excess_m':.1},lambda:None,None)
        self.assertEqual(checks[0]['status'],'fail');self.assertFalse(raw['initial_relations'][0]['satisfied'])

    def test_native_joint_axis_fault_is_detected_by_same_geometry_checker(self):
        from task_generator.native_negative import measure_seed_negative
        from task_generator.native_verifier_child import _joint_measurements
        from task_generator.oracle_checks import evaluate_geometry
        context=self.context();condition=context.config['definition']['goal']['conditions'][0]
        self.assertEqual(evaluate_geometry('joint',_joint_measurements(context,condition,{'joint':'hinge'}))['status'],'pass')
        checks,raw=measure_seed_negative(context,{'kind':'oracle_joint_axis_invalid','condition_id':'joint_goal'},lambda:None,None)
        self.assertEqual(raw['axis_norm'],0);self.assertEqual(checks[0]['status'],'fail')

    def test_path_control_checks_an_actual_blocked_native_sweep(self):
        from task_generator.native_negative import measure_seed_negative
        from task_generator.native_protocol import default_protocol
        context=self.context();context.profile['robot_binding']={'site_name':'eef','joint_names':['hinge']};context.profile['kinematics']=default_protocol()['kinematics']
        from unittest.mock import patch
        from task_generator.path_search import find_local_path
        context.seed=7;heartbeat=lambda:None
        with patch('task_generator.path_search.find_local_path',wraps=find_local_path) as actual_search:
            checks,raw=measure_seed_negative(context,{'kind':'oracle_path_blocked','obstacle_geom':'table'},heartbeat,None)
        actual_search.assert_called_once()
        self.assertEqual(actual_search.call_args.kwargs['seed'],7)
        self.assertIs(actual_search.call_args.kwargs['heartbeat'],heartbeat)
        self.assertEqual(checks[0]['status'],'unknown');self.assertGreater(raw['samples_checked'],0)
        self.assertIn('collision',raw['reason'])

    def test_local_v2_collision_controls_compare_real_positive_and_identical_blocked_interval(self):
        from task_generator.native_negative import measure_seed_negative
        from task_generator.native_protocol import default_protocol
        from unittest.mock import patch
        for kind in ('oracle_path_blocked','oracle_object_corridor_blocked'):
            with self.subTest(kind=kind):
                context=self.context();context.seed=7
                context.profile.update(oracle_protocol='necessary_local_v2',robot_binding={'site_name':'eef','joint_names':['hinge']},kinematics=default_protocol()['kinematics'])
                with patch('task_generator.path_search.find_local_path',side_effect=AssertionError('global search is not the local negative checker')):
                    checks,raw=measure_seed_negative(context,{'kind':kind,'obstacle_geom':'table','entity':'object'},lambda:None,None)
                self.assertEqual(raw['baseline']['status'],'pass');self.assertTrue(raw['fault_injected'])
                self.assertEqual(raw['positive_interval'],raw['negative_interval'])
                self.assertEqual(checks[0]['status'],'unknown');self.assertTrue(raw['collision_evidence']['violating_contacts'])
                self.assertGreater(raw['baseline']['samples_checked'],0);self.assertGreater(raw['samples_checked'],0)

    def test_static_penetration_control_uses_independent_moving_collision_target(self):
        from task_generator.native_verifier_child import apply_calibration_fault
        from task_generator.physics import measure_native
        context=self.context()
        # The table and fixture root are welded to world; their overlap creates
        # no native contact. A real moving geom remains available in the scene.
        context.bindings['table']={'body_id':0,'joint_ids':[],'geom_ids':{'table':0}}
        # Use an independent fixed root with a physical shape.
        import mujoco
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><body name="fixed" pos="1 0 0"><geom name="fixed_geom" type="box" size=".03 .03 .03"/></body><body name="dynamic"><freejoint/><geom name="dynamic_geom" type="box" size=".04 .04 .04" mass="1"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        context.model=model;context.data=data;context.bindings={'fixed':{'body_id':1,'joint_ids':[],'geom_ids':{'fixed_geom':0}}}
        apply_calibration_fault(context,{'kind':'deep_penetration','entity':'fixed','independent_moving_target':True})
        measured=measure_native(model,data,[1])
        self.assertTrue(measured['contacts'])
        self.assertGreater(max(c['penetration_m'] for c in measured['contacts']),.003)

    def test_object_corridor_control_observes_actual_collision(self):
        from task_generator.native_negative import measure_seed_negative
        from task_generator.native_protocol import default_protocol
        context=self.context();context.profile['kinematics']=default_protocol()['kinematics']
        checks,raw=measure_seed_negative(context,{'kind':'oracle_object_corridor_blocked','obstacle_geom':'table','entity':'object'},lambda:None,None)
        self.assertEqual(checks[0]['check_id'],'oracle.object_sweep')
        self.assertEqual(checks[0]['status'],'unknown')
        self.assertGreater(raw['samples_checked'],0)
        self.assertIn('collision',raw['reason'])
