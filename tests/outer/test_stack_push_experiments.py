"""Offline contracts only. No native model or Oracle evidence is produced."""
import copy
import unittest
from pathlib import Path
import json


class StackPushExperimentContracts(unittest.TestCase):
    def template(self):
        config=json.loads((Path(__file__).parents[1]/'fixtures/outer/05-generator-resolved.json').read_text())['config']
        return copy.deepcopy(config), {'profiles':{},'assets':{},'structures':{},'runtime_lock':{'robot':'MountedPanda'}}, {
            'manifest:robosuite/Stack/'+name:{'asset_ref':'asset:source/'+name,'category':'source_'+name,'source_refs':['source:actual:stack'],'source_hashes':{'/actual/source.xml':'a'*64},'factory':'serialized_mjcf','procedural_xml':{'path':'/actual/'+name+'.xml','sha256':'b'*64},'native_kind':'object','native_binding':{'body':'{entity}_main','joints':['{entity}_joint0'],'geoms':['{entity}_g0'],'sites':['{entity}_default_site']},'measured_source_geometry':{'size_m':[size]*3,'lower_m':[-size/2]*3,'upper_m':[size/2]*3,'body_mass_kg':mass}}
            for name,size,mass in [('cubeA',.04,.064),('cubeB',.05,.125)]}

    def test_family_specific_disabled_profiles_preserve_actual_source_asset(self):
        from task_generator.stack_push_experiments import prepare_candidate
        c,cat,assets=self.template();before=copy.deepcopy(assets)
        for family in ('F04','F05'):
            config,catalog=prepare_candidate(c,cat,assets,family=family,support_height_m=.9,pusher_geoms=['actual_leftpad','actual_rightpad'])
            self.assertEqual(config['definition']['family'],family)
            self.assertEqual(config['verification_profile'],f'verify:{family}:native_experiment_v1')
            self.assertIs(catalog['profiles'][config['verification_profile']]['enabled'],False)
            self.assertNotEqual(config['verification_profile'],c['verification_profile'])
            self.assertFalse(any('F01' in key or 'lift_held' in key for key in catalog['profiles']))
            self.assertIn(family,config['runtime_profile'])
            for row in config['asset_bindings']:
                observed=catalog['assets'][row['manifest_id']]
                source=assets['manifest:robosuite/Stack/'+('cubeA' if row['entity']=='a' else 'cubeB')]
                for key in ('asset_ref','source_hashes','procedural_xml','native_binding','measured_source_geometry'):
                    self.assertEqual(observed[key],source[key])
            if family=='F05':
                self.assertTrue(config['definition']['goal']['process_constraints'])
                self.assertEqual(len(config['definition']['goal']['conditions']),1)
                leaf=catalog['profiles'][config['definition']['goal']['conditions'][0]['profile_ref']]
                self.assertEqual(leaf['region_provenance']['kind'],'candidate_design')
                self.assertEqual(leaf['public_goal_visibility'],'not_supplied_diagnostic_only')
                structure=catalog['structures'][config['definition']['references'][0]['structure_id']]
                self.assertIn('push_the_plate',structure['source_benchmark_reference'])
        self.assertEqual(assets,before)

    def test_missing_measurements_and_pusher_binding_fail_closed(self):
        from task_generator.stack_push_experiments import prepare_candidate
        c,cat,assets=self.template();del assets['manifest:robosuite/Stack/cubeA']['measured_source_geometry']
        with self.assertRaisesRegex(ValueError,'measured'):
            prepare_candidate(c,cat,assets,family='F04',support_height_m=.9,pusher_geoms=[])
        c,cat,assets=self.template()
        with self.assertRaisesRegex(ValueError,'pusher'):
            prepare_candidate(c,cat,assets,family='F05',support_height_m=.9,pusher_geoms=[])

    def test_position_reference_smooths_candidate_without_altering_endpoints_or_count(self):
        from task_generator.stack_push_experiments import position_reference
        points=[position_reference([0.,0.,1.],[.12,.24,1.1],i,100) for i in range(1,101)]
        self.assertEqual(points[-1],[.12,.24,1.1])
        self.assertLess(points[0][0],.0001)
        self.assertLess(max(b[0]-a[0] for a,b in zip(points,points[1:])),.002)
        with self.assertRaisesRegex(ValueError,'count|step'):
            position_reference([0.,0.,1.],[.1,.1,1.],0,100)

    def test_push_history_needs_actual_force_and_continuous_support_not_monitor_label(self):
        from task_generator.stack_push_experiments import evaluate_push_history
        samples=[{'time':0.,'process':{'bottom_height_m':.9,'table_contact':True,'grasped':False,'contact_push':False},'forces':{'support_normal_force_n':0.,'pusher_normal_force_n':0.}}, {'time':.002,'process':{'bottom_height_m':.8999,'table_contact':True,'grasped':False,'contact_push':True},'forces':{'support_normal_force_n':.6,'pusher_normal_force_n':1.}}]
        self.assertTrue(evaluate_push_history(samples,support_height_m=.9,max_lift_m=.005)['valid'])
        unsupported=copy.deepcopy(samples);unsupported[1]['process']['table_contact']=False
        self.assertFalse(evaluate_push_history(unsupported,support_height_m=.9,max_lift_m=.005)['valid'])
        contradictory=copy.deepcopy(samples);contradictory[1]['forces']['pusher_normal_force_n']=0.
        with self.assertRaisesRegex(ValueError,'force'):
            evaluate_push_history(contradictory,support_height_m=.9,max_lift_m=.005)
        grasped=copy.deepcopy(samples);grasped[1]['process']['grasped']=True
        self.assertTrue(evaluate_push_history(grasped,support_height_m=.9,max_lift_m=.005)['violated'])

    def test_push_open_target_stays_inside_actual_source_position_servo_ranges(self):
        from task_generator.stack_push_experiments import push_open_ctrl_targets
        plan={'status':'supported','actuator_ctrlrange':[[0.,.04],[-.04,0.]]}
        self.assertEqual(push_open_ctrl_targets(plan,feature_m=.04),[.03,-.03])
        with self.assertRaisesRegex(ValueError,'aperture|fit'):
            push_open_ctrl_targets(plan,feature_m=.08)
        with self.assertRaisesRegex(ValueError,'source|range'):
            push_open_ctrl_targets({'status':'supported','actuator_ctrlrange':[[-.04,.04],[-.04,.04]]},feature_m=.04)

    def test_new_pose_domain_is_declared_and_does_not_mutate_fixed_layout_control(self):
        from task_generator.stack_push_experiments import prepare_candidate, with_pose_domain
        c,cat,assets=self.template();fixed,source=prepare_candidate(c,cat,assets,family='F04',support_height_m=.9,pusher_geoms=[])
        varied,catalog=with_pose_domain(fixed,source,xy_radius_m=.004,yaw_radius_rad=.03)
        self.assertNotEqual(varied['definition']['task_id'],fixed['definition']['task_id'])
        self.assertEqual(varied['definition']['initialization']['allowed_vary'],['object_xy','object_yaw'])
        self.assertTrue(all(x['position_radius_m']==.004 and x['rotation_radius_rad']==.03 for x in varied['initialization_parameters']))
        self.assertTrue(all(x['position_radius_m']==0 for x in fixed['initialization_parameters']))
        self.assertEqual(catalog['profiles'][varied['definition']['initialization']['profile_ref']]['pose_domain_provenance']['kind'],'candidate_design')

    def test_actual_joint_delta_mapping_records_clipping_without_state_writes(self):
        from task_generator.stack_push_experiments import joint_delta_action
        result=joint_delta_action([0.]*7,[.025]*6+[1.],[.05]*7)
        self.assertEqual(result['action'],[.5]*6+[1.,0.])
        self.assertEqual(result['clipped'],[False]*6+[True])
        with self.assertRaisesRegex(ValueError,'seven|finite'):
            joint_delta_action([0.]*6,[0.]*6,[.05]*6)

    def test_versioned_geometry_floor_support_keeps_strict_result_and_rejects_hover(self):
        from task_generator.stack_push_experiments import evaluate_floor_support
        samples=[{'time':0.,'process':{'bottom_height_m':.8999,'table_contact':True,'grasped':False,'contact_push':False},'forces':{'support_normal_force_n':.6,'pusher_normal_force_n':0.},'support_geometry':{'bottom_gap_m':-.0001,'com_inside':True,'support_up_dot':1.},'support_normal_velocity_m_s':0.}, {'time':.002,'process':{'bottom_height_m':.900004,'table_contact':False,'grasped':False,'contact_push':True},'forces':{'support_normal_force_n':0.,'pusher_normal_force_n':1.},'support_geometry':{'bottom_gap_m':.000004,'com_inside':True,'support_up_dot':1.},'support_normal_velocity_m_s':.001}]
        result=evaluate_floor_support(samples,feature_m=.04,support_height_m=.9,max_lift_m=.005,max_penetration_m=.002)
        self.assertTrue(result['valid']);self.assertEqual(result['geometry_floor_m'],1e-5)
        self.assertFalse(result['strict_contact_history']['valid'])
        hover=copy.deepcopy(samples);hover[1]['support_geometry']['bottom_gap_m']=.05;hover[1]['process']['bottom_height_m']=.95
        self.assertFalse(evaluate_floor_support(hover,feature_m=.04,support_height_m=.9,max_lift_m=.005,max_penetration_m=.002)['valid'])
        missing=copy.deepcopy(samples);del missing[1]['support_normal_velocity_m_s']
        with self.assertRaisesRegex(ValueError,'velocity|support'):
            evaluate_floor_support(missing,feature_m=.04,support_height_m=.9,max_lift_m=.005,max_penetration_m=.002)

    def test_support_velocity_uses_bound_table_geometry_not_report_dictionary(self):
        from task_generator.stack_push_experiments import support_normal_velocity
        self.assertEqual(support_normal_velocity([1.,2.,3.,0.,0.,0.],{'top_normal':[0.,0.,1.]}),3.)
        self.assertEqual(support_normal_velocity([1.,2.,3.,0.,0.,0.],{'top_normal':[1.,0.,0.]}),1.)
        with self.assertRaisesRegex(ValueError,'geometry|normal'):
            support_normal_velocity([1.,2.,3.,0.,0.,0.],{'status':'unknown','rows':[]})

    def test_reference_progress_waits_for_actual_joint_tracking(self):
        from task_generator.stack_push_experiments import joint_reference_reached
        self.assertTrue(joint_reference_reached([0.]*7,[.005]*7,tolerance_rad=.01))
        self.assertFalse(joint_reference_reached([0.]*7,[.02]+[0.]*6,tolerance_rad=.01))
        with self.assertRaisesRegex(ValueError,'finite|seven|tolerance'):
            joint_reference_reached([0.]*7,[0.]*7,tolerance_rad=0.)

    def test_endpoint_only_and_finite_miss_never_become_oracle_pass(self):
        from task_generator.stack_push_experiments import summarize_candidate
        rows=[{'time':0.,'phase':'initial','goal':False,'physics_pass':True,'process':{'contact_push':False,'grasped':False,'bottom_height_m':.9}}, {'time':.05,'phase':'finish','goal':True,'physics_pass':True,'process':{'contact_push':False,'grasped':False,'bottom_height_m':.9}}]
        result=summarize_candidate('F05',rows,expected_phases=['initial','finish'],process_valid=False)
        self.assertEqual(result['status'],'unknown');self.assertFalse(result['qualified'])
        rows[-1]['physics_pass']=False
        self.assertEqual(summarize_candidate('F05',rows,expected_phases=['initial','finish'],process_valid=False)['status'],'fail')
        with self.assertRaisesRegex(ValueError,'phase|nonempty'):
            summarize_candidate('F04',[],expected_phases=['initial','finish'])


if __name__=='__main__':unittest.main()
