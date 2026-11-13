import unittest
from task_generator.stage_context import stage_plan,predecessor_values

class StageContextTests(unittest.TestCase):
    def config(self):
        return {'definition':{'goal':{'mode':'ordered','conditions':[{'id':c} for c in 'abcd'],'order_edges':[['a','c'],['b','d'],['c','d']]}}}
    def test_only_actual_transitive_predecessors_are_installed(self):
        plan=stage_plan(self.config());deltas={'a':{'door':[.4]},'b':{'other':[.7]},'c':{'object':[1]}}
        self.assertEqual(predecessor_values('c',plan,deltas)['joint_values'],{'door':[.4]})
        self.assertEqual(predecessor_values('d',plan,deltas)['joint_values'],{'door':[.4],'other':[.7],'object':[1]})
    def test_parallel_conflicts_remain_unknown_but_ordered_updates_are_valid(self):
        plan=stage_plan(self.config());deltas={'a':{'door':[.4]},'b':{'door':[.7]},'c':{'door':[.8]}}
        self.assertEqual(predecessor_values('d',plan,deltas)['status'],'unknown')
        self.assertEqual(predecessor_values('c',plan,deltas)['status'],'pass')
    def test_simultaneous_goal_has_one_initial_stage(self):
        config=self.config();config['definition']['goal']['mode']='simultaneous_terminal'
        plan=stage_plan(config);self.assertEqual(len(plan),1);self.assertEqual(plan[0]['condition_ids'],list('abcd'))

    def test_automatic_push_requires_finite_bounded_probe_definition(self):
        from task_generator.native_auto import validate_automatic_plan
        from types import SimpleNamespace
        plan=[SimpleNamespace(kind='push_process')]
        definition={'schema_version':'automatic_native_v1','generator':'source_functional_v1','search':{'gripper_closure_samples':2,'push_probe':{'duration_s':float('inf'),'translation_per_control_m':.005}}}
        with self.assertRaisesRegex(ValueError,'bounded push'):validate_automatic_plan(plan,definition)
        definition['search']['push_probe']['duration_s']=.2
        self.assertTrue(validate_automatic_plan(plan,definition))

    def test_carried_target_access_keeps_measured_transport_failure(self):
        from task_generator.native_auto import carried_target_group
        # Actual matrix F01 endpoint IK passed, but an unrelated home-to-target
        # empty-hand sweep collided. Access must instead use the carried path.
        ik={'status':'pass','qpos':[.1]}
        good={'status':'pass','reason':'native_measured_attachment_corridor','samples_checked':9,'ik':ik,'path':{'status':'pass','samples_checked':9}}
        self.assertEqual(carried_target_group(good)['status'],'pass')
        bad=dict(good,status='unknown',reason='candidate_attached_sweep_collision',collision_evidence={'violating_contacts':[{'signed_distance_m':-.005246194807207389,'allowed_depth_m':.003}]})
        row=carried_target_group(bad)
        self.assertEqual(row['status'],'unknown')
        self.assertEqual(row['attempts'][0]['path']['collision_evidence'],bad['collision_evidence'])
        self.assertEqual(carried_target_group({'status':'unknown','reason':'actual_bilateral_grasp_candidate_missing','samples_checked':0})['status'],'unknown')

    def test_planar_region_adversaries_change_constrained_coordinates(self):
        from task_generator.native_auto import coordinate_adversaries
        profile={'region_xy_lower_m':[-.1,.1],'region_xy_upper_m':[.1,.3]}
        base=[0.,.2,.9,1.,0.,0.,0.]
        rows=coordinate_adversaries(base,profile,2.)
        self.assertEqual(len(rows),3)
        for pose in rows:
            self.assertFalse(-.1<=pose[0]<=.1 and .1<=pose[1]<=.3)
            self.assertEqual(pose[2:],base[2:])
