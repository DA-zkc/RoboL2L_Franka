"""Source burner goals keep the passive axis and original strict L2 rule."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import patch


def burner_profile():
    return dict(mechanism='rotary_knob',joint_ref='device_knob',joint_type='hinge',axis=[0,0,1],limits=[-1.57,0],target_interval=[-1.22,-.62],state_label='on',require_released=False,source_refs=['locked:benchmark'],geometry_refs=['locked:geometry'],source_joint_couplings=[dict(joint1='device_knob',joint2='device_burner',polycoef=[0,174,0,0,0],source_refs=['locked:source_equality'])],benchmark_goal=dict(joint_refs=['device_knob','device_burner'],target=[-.92,-.01],threshold_l2=.3,source_refs=['locked:kitchen_envs.py']))


class CoupledArticulationTests(unittest.TestCase):
    def test_entire_mechanism_sweep_moves_and_collision_checks_passive_source_axis(self):
        import sys
        from task_generator.kinematics import check_joint_sweep
        model=SimpleNamespace(njnt=2,jnt_type=[2,2],jnt_limited=[True,True],jnt_qposadr=[0,1],jnt_range=[[0,1],[-.1,0]])
        data=SimpleNamespace(qpos=[0.,0.])
        parameters=dict(attempts=8,max_iterations=100,position_tolerance_m=.002,rotation_tolerance_rad=.08,damping=.0001,max_joint_step=.1,rotation_weight_m_per_rad=.1,max_penetration_m=.00001,sweep_translation_step_m=.01,sweep_rotation_step_rad=.03,sweep_joint_step=.03)
        seen=[]
        def collision(state,p):seen.append(list(state.qpos));return state.qpos[1]>=-.04
        with patch.dict(sys.modules,{'mujoco':SimpleNamespace(mj_forward=lambda *args:None)}),patch('task_generator.kinematics.clone_native_data',side_effect=lambda model,state:copy.deepcopy(state)),patch('task_generator.kinematics._collision_free',side_effect=collision),patch('task_generator.kinematics.collision_evidence',return_value={'actual_passive_collision':True}):
            result=check_joint_sweep(model,data,0,[.8,.8],parameters=parameters,coupled_joint_values=lambda value:{1:-value/10})
        self.assertEqual(result['status'],'unknown')
        self.assertTrue(all(abs(row[1]+row[0]/10)<1e-12 for row in seen))
        self.assertEqual(data.qpos,[0,0])

    def test_real_secondary_coordinate_is_required_and_joint_goal_uses_original_l2(self):
        from runtime_plugins.tg_generated_env.articulated import evaluate_joint_state,validate_articulation
        p=burner_profile();validate_articulation('F11a',p)
        self.assertTrue(evaluate_joint_state(-.92,p,joint_values={'device_knob':-.92,'device_burner':-.92/174},grasped=False,gripper_contact=False))
        self.assertFalse(evaluate_joint_state(-.92,p,joint_values={'device_knob':-.92,'device_burner':.4},grasped=False,gripper_contact=False))
        self.assertFalse(evaluate_joint_state(-.62,p,joint_values={'device_knob':-.62,'device_burner':0},grasped=False,gripper_contact=False))
        with self.assertRaisesRegex(ValueError,'benchmark.*coordinate'):
            evaluate_joint_state(-.92,p,grasped=False,gripper_contact=False)

    def test_source_affine_coupling_projects_passive_without_new_operation(self):
        from runtime_plugins.tg_generated_env.articulated import articulation_joint_values
        p=burner_profile();self.assertEqual(articulation_joint_values(p,-.87),{'device_knob':[-.87],'device_burner':[-.005]})
        p['source_joint_couplings'][0]['polycoef']=[.1,2,0,0,0]
        self.assertEqual(articulation_joint_values(p,.4),{'device_knob':[.4],'device_burner':[.15000000000000002]})

    def test_binding_renders_every_named_benchmark_and_coupling_coordinate(self):
        from runtime_plugins.tg_generated_env.articulated import bind_articulation_profile
        p=burner_profile();p['joint_ref']='{entity}_knob';p['benchmark_goal']['joint_refs']=['{entity}_knob','{entity}_burner'];p['source_joint_couplings'][0].update(joint1='{entity}_knob',joint2='{entity}_burner')
        bound=bind_articulation_profile(p,'component_1_device')
        self.assertEqual(bound['joint_ref'],'component_1_device_knob')
        self.assertEqual(bound['benchmark_goal']['joint_refs'],['component_1_device_knob','component_1_device_burner'])
        self.assertEqual(bound['source_joint_couplings'][0]['joint2'],'component_1_device_burner')
        self.assertEqual(p['joint_ref'],'{entity}_knob')

    def test_passive_same_fixture_joint_needs_physics_not_an_invented_core_family(self):
        from tests.generator.test_articulated_bindings import ArticulatedCompilerTests
        from task_generator.config import resolve_bindings
        config,catalog=ArticulatedCompilerTests().fixture('F11a');asset=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        passive=dict(joint_ref='{entity}_passive',joint_type='slide',axis=[0,0,-1],limits=[-.009,0],source_refs=['locked:benchmark'],geometry_refs=['locked:geometry'])
        asset['scalar_joints'].append(passive);asset['native_binding']['joints'].append('{entity}_passive')
        config['initialization_parameters'][0]['joints'].append(dict(joint_ref='can_passive',distribution='constant',range_rad_or_m=[0,0]))
        bound=resolve_bindings(config,catalog)
        self.assertEqual(len(bound['assets'][0]['scalar_joints']),2)
        bad=copy.deepcopy(catalog);bad['assets'][config['asset_bindings'][0]['manifest_id']]['scalar_joints'][-1]['geometry_refs']=[]
        with self.assertRaisesRegex(ValueError,'physical evidence'):resolve_bindings(config,bad)
