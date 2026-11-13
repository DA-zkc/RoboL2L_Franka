import unittest
from types import SimpleNamespace
from task_generator.native_negative import seed_negative_control_plan


class NativeNegativePlanTests(unittest.TestCase):
    def test_definitions_cover_goal_input_and_keep_separate_search_misses(self):
        config={'definition':{'scene':{'relations':[{'kind':'on','subject':'object','target':'workspace.table'}]},'goal':{'conditions':[{'id':'lift','predicate':'lifted_held'}]}}}
        context=SimpleNamespace(config=config,bindings={'object':{'joint_names':['object_free'],'joint_ids':[0]}},model=SimpleNamespace(jnt_type=[0]))
        profile={'robot_binding':{'joint_names':['arm']},'required_checks':{'global_checks':['config_bindings','native_model_fidelity','goal_checker_controls','runtime_reopen'],'seed_checks':['mass_inertia_valid','native_state_finite','collision_geometry','target_workspace','penetration','joint_limits','reset_rgb','goal_false_at_reset','initial_conditions','initial_hold_stability','oracle.grasp','oracle.key_poses','oracle.local_path','oracle.object_sweep','oracle.shared_scene']}}
        plan=seed_negative_control_plan(context,profile)
        self.assertNotIn('goal_false_at_reset',plan['missing_checks'])
        self.assertIn('config_bindings',plan['missing_checks'])
        self.assertEqual(next(row for row in plan['controls'] if row['check_id']=='goal_false_at_reset')['fault']['kind'],'goal_initialized')
        kinds={row.get('kind'):row for row in plan['controls'] if row.get('kind')}
        self.assertEqual(set(kinds),{'ik_search_miss','path_search_miss'})
        self.assertNotEqual(kinds['ik_search_miss']['fault']['kind'],kinds['path_search_miss']['fault']['kind'])
        self.assertEqual(kinds['path_search_miss']['expected_status'],'unknown')
        self.assertNotIn('qualified',plan)

    def test_non_grasp_transport_control_blocks_object_not_only_robot_access(self):
        config={'definition':{'scene':{'relations':[]},'goal':{'conditions':[{'id':'push','predicate':'pushed_to_region','subject':'object'}]}}}
        context=SimpleNamespace(config=config,bindings={'object':{'joint_names':['free'],'joint_ids':[0]}},model=SimpleNamespace(jnt_type=[0]))
        profile={'robot_binding':{'joint_names':['arm']},'required_checks':{'global_checks':[],'seed_checks':['oracle.object_sweep']}}
        controls=seed_negative_control_plan(context,profile)['controls']
        row=next(row for row in controls if row['check_id']=='oracle.object_sweep')
        self.assertEqual(row['fault']['kind'],'oracle_object_corridor_blocked')
        self.assertEqual(row['fault']['entity'],'object')
        self.assertEqual(row['expected_status'],'unknown')
        penetration=next(row for row in controls if row['check_id']=='penetration')
        self.assertTrue(penetration['fault']['independent_moving_target'])
