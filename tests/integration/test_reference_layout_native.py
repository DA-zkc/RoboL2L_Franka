"""CPU source layout search preserves all entities and source state."""
import os,unittest

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class ReferenceLayoutNativeTests(unittest.TestCase):
    def test_cross_component_collision_is_repaired_and_state_is_restored(self):
        import mujoco,numpy as np
        from task_generator.reference_layout import find_reference_layout,install_reference_initialization
        xml='<mujoco><worldbody><geom name="table_collision" type="box" pos="0 0 .85" size=".5 .6 .05"/><body name="a" pos="0 0 .92999"><freejoint name="a_joint"/><geom name="a_geom" type="box" size=".03 .03 .03"/></body><body name="b" pos=".02 0 .92999"><freejoint name="b_joint"/><geom name="b_geom" type="box" size=".03 .03 .03"/></body></worldbody></mujoco>'
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data);before=data.qpos.copy();positions=model.body_pos.copy()
        bindings=[dict(entity=name,body=name,joints=[name+'_joint']) for name in ('a','b')]
        data.qpos[2]=2.;data.qvel[:]=3.
        install_reference_initialization(model,data,bindings,[dict(entity=name,position_m=[x,0,.92999],rpy_rad=[0,0,0],joints=[]) for name,x in [('a',0),('b',.02)]])
        self.assertTrue(np.allclose(data.qpos,before));self.assertTrue(np.all(data.qvel==0))
        relations=[dict(kind='on',subject=name,target='workspace.table') for name in ('a','b')]
        observed=find_reference_layout(model,data,bindings,[['a'],['b']],relations,max_penetration_m=.003,grid_points=5,search=False)
        self.assertEqual(observed['status'],'unknown');self.assertTrue(observed['initial']['cross_contacts'])
        result=find_reference_layout(model,data,bindings,[['a'],['b']],relations,max_penetration_m=.003,grid_points=5)
        self.assertEqual(result['status'],'pass');self.assertEqual(len(result['translations']),2)
        self.assertFalse(result['selected']['cross_contacts']);self.assertTrue(all(row['satisfied'] for row in result['selected']['table_support']))
        self.assertTrue(np.array_equal(data.qpos,before));self.assertTrue(np.array_equal(model.body_pos,positions))
        rechecked=find_reference_layout(model,data,bindings,[['a'],['b']],relations,max_penetration_m=.003,grid_points=5,settle_duration_s=.5,preferred_translations=result['translations'])
        self.assertEqual(rechecked['status'],'pass');self.assertEqual(rechecked['samples_checked'],2)
        self.assertTrue(np.array_equal(data.qpos,before))

    def test_uncontrolled_robot_is_a_fixed_obstacle_not_a_zero_action_rollout(self):
        import mujoco,numpy as np
        from task_generator.reference_layout import find_reference_layout
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="table_collision" type="box" pos="0 0 .85" size=".5 .6 .05"/><body name="object" pos="0 0 .92999"><freejoint name="object_joint"/><geom size=".03 .03 .03" type="box"/></body><body name="robot" pos="0 0 1.3"><joint name="robot_slide" type="slide" axis="0 0 1"/><geom size=".04"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data);before=data.qpos.copy()
        result=find_reference_layout(model,data,[dict(entity='object',body='object',joints=['object_joint'])],[['object']],[dict(kind='on',subject='object',target='workspace.table')],max_penetration_m=.003,settle_duration_s=.5)
        self.assertEqual(result['status'],'pass')
        self.assertEqual(result['selected']['robot_observation_mode'],'fixed_original_reset_obstacle_not_controller_probe')
        self.assertTrue(np.array_equal(before,data.qpos))

    def test_static_cross_entity_overlap_is_not_hidden_by_empty_solver_contacts(self):
        import mujoco
        from task_generator.reference_layout import find_reference_layout
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="table_collision" type="box" pos="0 0 .85" size=".5 .6 .05"/><body name="a" pos="0 0 .95"><geom name="a_geom" type="box" size=".05 .05 .05"/></body><body name="b" pos=".04 0 .95"><geom name="b_geom" type="box" size=".05 .05 .05"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        self.assertEqual(data.ncon,0)
        bindings=[dict(entity=name,body=name,joints=[]) for name in ('a','b')]
        initial=find_reference_layout(model,data,bindings,[['a'],['b']],[],max_penetration_m=.003,search=False)
        self.assertEqual(initial['status'],'unknown')
        self.assertTrue(initial['initial']['cross_contacts'])
        same_component=find_reference_layout(model,data,bindings,[['a','b']],[],max_penetration_m=.003)
        self.assertEqual(same_component['status'],'unknown');self.assertTrue(same_component['initial']['source_internal_contacts'])
        fixed=find_reference_layout(model,data,bindings,[['a'],['b']],[],max_penetration_m=.003,grid_points=5)
        self.assertEqual(fixed['status'],'pass');self.assertFalse(fixed['selected']['cross_contacts'])

    def test_reference_fixture_mount_uses_actual_geometry_and_preserves_dynamic_pose(self):
        import mujoco,numpy as np
        from task_generator.reference_layout import project_reference_fixture_mounts
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="table_collision" type="box" pos="0 0 .85" size=".5 .6 .05"/><body name="fixture" pos="0 0 .9"><geom name="base" size=".05 .05 .02" type="box"/></body><body name="object" pos=".2 0 .93"><freejoint name="object_joint"/><geom size=".03 .03 .03" type="box"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data);positions=model.body_pos.copy();qpos=data.qpos.copy()
        config=dict(definition=dict(scene=dict(relations=[dict(kind='fixed_to',subject='fixture',target='workspace.table'),dict(kind='on',subject='object',target='workspace.table')])),initialization_parameters=[dict(entity='fixture',position_m=[0,0,.9],rpy_rad=[0,0,0],joints=[]),dict(entity='object',position_m=[.2,0,.93],rpy_rad=[0,0,0],joints=[])])
        result=project_reference_fixture_mounts(config,model,data,[dict(entity='fixture',body='fixture',joints=[]),dict(entity='object',body='object',joints=['object_joint'])],source_geometry_refs=[])
        self.assertAlmostEqual(result['config']['initialization_parameters'][0]['position_m'][2],.92)
        self.assertEqual(result['config']['initialization_parameters'][1],config['initialization_parameters'][1])
        self.assertAlmostEqual(result['changes'][0]['translation_m'][2],.02)
        self.assertTrue(np.array_equal(model.body_pos,positions));self.assertTrue(np.array_equal(data.qpos,qpos))

    def test_fixture_mount_follows_rotated_table_normal(self):
        import mujoco
        from task_generator.reference_layout import project_reference_fixture_mounts
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="table_collision" type="box" quat=".7071067811865476 0 .7071067811865476 0" size=".5 .6 .05"/><body name="fixture"><geom type="box" size=".02 .03 .04"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        config=dict(definition=dict(scene=dict(relations=[dict(kind='fixed_to',subject='fixture',target='workspace.table')])),initialization_parameters=[dict(entity='fixture',position_m=[0,0,0],rpy_rad=[0,0,0],joints=[])])
        result=project_reference_fixture_mounts(config,model,data,[dict(entity='fixture',body='fixture',joints=[])],source_geometry_refs=[])
        position=result['config']['initialization_parameters'][0]['position_m']
        self.assertAlmostEqual(position[0],.07);self.assertAlmostEqual(position[1],0);self.assertAlmostEqual(position[2],0)

    def test_fatal_candidate_is_recorded_then_next_candidate_and_state_restore(self):
        import mujoco,numpy as np
        from unittest.mock import patch
        from task_generator.reference_layout import find_reference_layout
        model=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom name="table_collision" type="box" pos="0 0 .85" size=".5 .6 .05"/><body name="a" pos="0 0 .92999"><freejoint name="a_joint"/><geom type="box" size=".03 .03 .03"/></body><body name="b" pos=".02 0 .92999"><freejoint name="b_joint"/><geom type="box" size=".03 .03 .03"/></body></worldbody></mujoco>')
        data=mujoco.MjData(model);mujoco.mj_forward(model,data);before=data.qpos.copy();real=mujoco.mj_forward;calls=[]
        def forward(m,d):
            calls.append(1)
            if len(calls)==3:
                d.qpos[:]=99
                raise mujoco.FatalError('injected rank-deficient candidate')
            return real(m,d)
        bindings=[dict(entity=n,body=n,joints=[n+'_joint']) for n in ('a','b')]
        relations=[dict(kind='on',subject=n,target='workspace.table') for n in ('a','b')]
        with patch.object(mujoco,'mj_forward',side_effect=forward):
            result=find_reference_layout(model,data,bindings,[['a'],['b']],relations,max_penetration_m=.003,grid_points=5)
        self.assertEqual(result['status'],'pass');self.assertEqual(len(result['candidate_errors']),1)
        self.assertEqual(result['candidate_errors'][0]['stage'],'install')
        self.assertIn('rank-deficient',result['candidate_errors'][0]['error'])
        self.assertTrue(np.array_equal(data.qpos,before))
