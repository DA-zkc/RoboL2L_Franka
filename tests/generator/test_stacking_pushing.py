import unittest
from runtime_plugins.tg_generated_env.stack_push import StableStack, stack_geometry_valid, region_contains, validate_stack_profile, validate_push_profile
from task_generator.goals import PushMonitor


class StackTests(unittest.TestCase):
    def test_com_supported_overhang_is_distinct_from_explicit_full_footprint(self):
        p=dict(self.profile(),support_criterion='center_of_mass_contact_v1')
        args=dict(contact=True,base_supported=True,subject_released=True,target_released=True,footprint_inside=False,com_inside=True,bottom_gap_m=0.,support_up_dot=1.,linear_speed_m_s=0.,angular_speed_rad_s=0.,penetration_m=0.)
        self.assertTrue(stack_geometry_valid(p,**args))
        self.assertFalse(stack_geometry_valid(p,**dict(args,com_inside=False)))
        p['support_criterion']='full_footprint_v1'
        self.assertFalse(stack_geometry_valid(p,**args))
    def chain(self):
        rows=[dict(id='upper',predicate='stack_stable',subject='a',target='b',profile_ref='upper'),dict(id='lower',predicate='stack_stable',subject='b',target='c',profile_ref='lower')]
        return rows,dict(upper=dict(self.profile(),support_geom='b_geom',base_support_geom='c_geom'),lower=dict(self.profile(),support_geom='c_geom',base_support_geom='table_collision'))

    def test_three_body_support_chain_is_a_grounded_dag(self):
        from runtime_plugins.tg_generated_env.stack_push import stack_support_order
        rows,profiles=self.chain()
        order,dependencies=stack_support_order(rows,profiles)
        self.assertEqual(order,['lower','upper']);self.assertEqual(dependencies,{'upper':'lower','lower':None})
        profiles['upper']['base_support_geom']='unbound_geom'
        with self.assertRaisesRegex(ValueError,'support'):stack_support_order(rows,profiles)

    def test_cycle_and_changed_lower_support_binding_are_rejected(self):
        from runtime_plugins.tg_generated_env.stack_push import stack_support_order
        rows,profiles=self.chain();rows.append(dict(id='cycle',predicate='stack_stable',subject='c',target='a',profile_ref='cycle'))
        profiles['cycle']=dict(self.profile(),support_geom='a_geom',base_support_geom='b_geom')
        with self.assertRaisesRegex(ValueError,'cycle'):stack_support_order(rows,profiles)
        rows,profiles=self.chain();profiles['upper']['base_support_condition_id']='missing'
        with self.assertRaises(ValueError):stack_support_order(rows,profiles)

    def test_native_chain_terminal_must_reach_welded_ground(self):
        from types import SimpleNamespace
        from runtime_plugins.tg_generated_env.stack_push import verify_native_stack_supports
        rows,profiles=self.chain()
        model=SimpleNamespace(nbody=4,ngeom=3,body_parentid=[0,0,0,0],geom_bodyid=[1,2,0],geom_contype=[1,1,1],geom_conaffinity=[1,1,1],geom_type=[6,6,6],body_weldid=[0,1,2,3])
        api=SimpleNamespace(_model=model,body_name2id=lambda name:{'b':1,'c':2}[name],geom_name2id=lambda name:{'b_geom':0,'c_geom':1,'table_collision':2}[name])
        env=SimpleNamespace(sim=SimpleNamespace(model=api),get_object=lambda name:SimpleNamespace(root_body=name))
        verify_native_stack_supports(env,rows,profiles)
        model.geom_bodyid[2]=3
        with self.assertRaisesRegex(ValueError,'fixed workspace'):verify_native_stack_supports(env,rows,profiles)

    def test_upper_stability_needs_current_grounded_stable_lower_link(self):
        from runtime_plugins.tg_generated_env.stack_push import observe_stack_chain
        rows,profiles=self.chain();trackers={c['id']:StableStack(.2) for c in rows}
        samples={'upper':True,'lower':True}
        def sample(condition,profile):return samples[condition['id']]
        self.assertEqual(observe_stack_chain(rows,profiles,trackers,0.,sample)[0],{'lower':False,'upper':False})
        self.assertEqual(observe_stack_chain(rows,profiles,trackers,.21,sample)[0],{'lower':True,'upper':True})
        self.assertTrue(observe_stack_chain(rows,profiles,trackers,.42,sample)[0]['upper'])
        samples['lower']=False
        values,candidates=observe_stack_chain(rows,profiles,trackers,.43,sample)
        self.assertFalse(values['upper']);self.assertFalse(candidates['upper'])
        # A floating touching cluster cannot start either stability clock.
        for tracker in trackers.values():tracker.reset()
        self.assertFalse(any(observe_stack_chain(rows,profiles,trackers,2.,sample)[0].values()))

    def profile(self):return dict(support_geom='base_g0',base_support_geom='table_collision',support_criterion='center_of_mass_contact_v1',support_tolerance_m=.002,support_margin_m=.001,min_support_up_dot=.99,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02,stable_duration_s=.2,max_penetration_m=.001,source_refs=['source@locked'])
    def test_stack_requires_real_contact_bottom_support_and_both_released(self):
        profile=self.profile();validate_stack_profile(profile)
        args=dict(contact=True,base_supported=True,subject_released=True,target_released=True,footprint_inside=True,com_inside=True,bottom_gap_m=0,support_up_dot=1.,linear_speed_m_s=0.,angular_speed_rad_s=0.,penetration_m=0.)
        self.assertTrue(stack_geometry_valid(profile,**args))
        for key in ('contact','base_supported','subject_released','target_released','com_inside'):
            self.assertFalse(stack_geometry_valid(profile,**dict(args,**{key:False})),key)
        for key,value in [('bottom_gap_m',.02),('support_up_dot',0.),('linear_speed_m_s',.1),('angular_speed_rad_s',.1),('penetration_m',.02)]:
            self.assertFalse(stack_geometry_valid(profile,**dict(args,**{key:value})),key)
    def test_stability_uses_simulation_time_not_number_of_queries(self):
        stack=StableStack(.2)
        self.assertFalse(stack.observe(True,1.))
        for _ in range(50):self.assertFalse(stack.observe(True,1.))
        self.assertTrue(stack.observe(True,1.21));self.assertFalse(stack.observe(False,1.22))
        self.assertFalse(stack.observe(True,1.23));stack.reset();self.assertFalse(stack.observe(True,1.5))


class PushTests(unittest.TestCase):
    def test_endpoint_and_non_grasp_contact_are_both_required(self):
        p=dict(region_xy_lower_m=[-.1,-.1],region_xy_upper_m=[.1,.1],support_height_m=.9,max_lift_m=.005,pusher_geoms=['finger_pad'],observation_cadence='physics_step',require_released=False,source_refs=['source@locked'])
        validate_push_profile(p)
        self.assertTrue(region_contains([-.02,-.02,.9],[.02,.02,.95],p))
        self.assertFalse(region_contains([.09,-.02,.9],[.12,.02,.95],p))
        monitor=PushMonitor(support_height_m=p['support_height_m'],max_lift_m=p['max_lift_m'])
        monitor.observe(bottom_height_m=.9,grasped=False);self.assertFalse(monitor.valid)
        monitor.observe(bottom_height_m=.9,grasped=False,contact_push=True);self.assertTrue(monitor.valid)
        monitor.observe(bottom_height_m=.91,grasped=False);self.assertFalse(monitor.valid)
        monitor.observe(bottom_height_m=.9,grasped=False,contact_push=True);self.assertFalse(monitor.valid)
        monitor.reset();monitor.observe(bottom_height_m=.9,grasped=True,contact_push=True);self.assertFalse(monitor.valid)

class StackPushCompilerTests(unittest.TestCase):
    def chain_fixture(self):
        import copy
        config,catalog=self.fixture('F04');task=config['definition']
        task['entities'].append(dict(task['entities'][1],id='base'))
        task['references'][0]['role_bindings'].append(dict(role='base',entities=['base']))
        structure=catalog['structures'][task['references'][0]['structure_id']];structure['roles'].append('base');structure['max_conditions']=2
        config['asset_bindings'].append(dict(config['asset_bindings'][1],entity='base'))
        config['initialization_parameters'].append(dict(copy.deepcopy(config['initialization_parameters'][1]),entity='base'))
        upper=catalog['profiles'][task['goal']['conditions'][0]['profile_ref']]
        upper.update(support_geom='basket_g1',base_support_geom='base_g1',base_support_condition_id='lower')
        catalog['profiles']['goal:lower']=dict(upper,support_geom='base_g1',base_support_geom='table_collision');catalog['profiles']['goal:lower'].pop('base_support_condition_id')
        task['goal']['conditions'].append(dict(id='lower',predicate='stack_stable',subject='basket',target='base',profile_ref='goal:lower'))
        return config,catalog

    def test_condition_rename_does_not_change_physical_support_identity(self):
        import copy
        from task_generator.compiler import physical_identity
        from task_generator.config import resolve_bindings
        config,catalog=self.chain_fixture();original=physical_identity(config,resolve_bindings(config,catalog),catalog)
        renamed=copy.deepcopy(config);other=copy.deepcopy(catalog)
        renamed['definition']['goal']['conditions'][0]['id']='renamed_upper';renamed['definition']['goal']['conditions'][1]['id']='renamed_lower'
        other['profiles'][renamed['definition']['goal']['conditions'][0]['profile_ref']]['base_support_condition_id']='renamed_lower'
        self.assertEqual(original,physical_identity(renamed,resolve_bindings(renamed,other),other))
        other['profiles']['goal:lower']['support_geom']='base_g2'
        other['profiles'][renamed['definition']['goal']['conditions'][0]['profile_ref']]['base_support_geom']='base_g2'
        self.assertNotEqual(original,physical_identity(renamed,resolve_bindings(renamed,other),other))

    def fixture(self,family):
        from tests.generator.test_config import fixture
        config,catalog=fixture('F03');task=config['definition'];task['family']=family;c=task['goal']['conditions'][0]
        c['predicate']={'F04':'stack_stable','F05':'pushed_to_region'}[family]
        if family=='F05':
            c['target']='workspace.push_region';task['goal']['process_constraints']=['process:push']
            process=dict(type='native_push_monitor_v1',support_height_m=.9,max_lift_m=.005,pusher_geoms=['finger_pad'],observation_cadence='physics_step',source_refs=['source@locked'],calibration_status='calibrated',calibration_refs=['fixture-only'])
            catalog['profiles']['process:push']=process
            catalog['profiles'][c['profile_ref']].update(region_xy_lower_m=[-.1,-.1],region_xy_upper_m=[.1,.1],require_released=False,process_profile='process:push')
        else:catalog['profiles'][c['profile_ref']].update(StackTests().profile())
        structure=catalog['structures'][task['references'][0]['structure_id']];structure.update(family=family,predicates=[c['predicate']])
        return config,catalog
    def test_native_compiler_supports_distinct_stacking_and_push_profiles(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        for family in ('F04','F05'):
            config,catalog=self.fixture(family)
            with tempfile.TemporaryDirectory() as tmp:self.assertEqual(build(config,Path(tmp)/'build',catalog)['schema_version'],'build_manifest_v1')
    def test_push_cannot_omit_real_process_binding(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F05');catalog['profiles']['process:push']['observation_cadence']='terminal_only'
        with self.assertRaisesRegex(ValueError,'physics-step'):resolve_bindings(config,catalog)

    def test_unrelated_grounded_fixture_does_not_change_rigid_stack_pair(self):
        import copy
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F04');task=config['definition']
        task['entities'].append(dict(task['entities'][0],id='fixture',asset_ref='asset:source/fixture'))
        task['references'][0]['role_bindings'].append(dict(role='support_fixture',entities=['fixture']))
        catalog['structures'][task['references'][0]['structure_id']]['roles'].append('support_fixture')
        config['asset_bindings'].append(dict(entity='fixture',asset_ref='asset:source/fixture',manifest_id='manifest:fixture'))
        config['initialization_parameters'].append(dict(copy.deepcopy(config['initialization_parameters'][1]),entity='fixture'))
        asset=copy.deepcopy(next(iter(catalog['assets'].values())))
        asset.update(asset_ref='asset:source/fixture',category='fixture',native_kind='fixture')
        asset['native_binding']['joints']=[];catalog['assets']['manifest:fixture']=asset
        self.assertEqual(len(resolve_bindings(config,catalog)['assets']),3)
        catalog['assets'][config['asset_bindings'][1]['manifest_id']]['native_kind']='fixture'
        catalog['assets'][config['asset_bindings'][1]['manifest_id']]['native_binding']['joints']=[]
        with self.assertRaisesRegex(ValueError,'free rigid'):resolve_bindings(config,catalog)
