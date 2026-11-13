"""Native identifiers follow explicit task roles and condition pairs."""
import copy
import json
from pathlib import Path
import unittest


class ProfileBindingTests(unittest.TestCase):
    def repeated(self):
        names=['north_item','west_item','south_support','east_support']
        assets=[dict(entity=name,native_binding=dict(body='{entity}_main',joints=['{entity}_joint0'],sites=['{entity}_site'],geoms=['{entity}_g0'])) for name in names]
        reference=dict(structure_id='source',role_bindings=[dict(role='item',entities=names[:2]),dict(role='support',entities=names[2:])])
        conditions=[dict(id='north_pair',predicate='on_released',subject=names[0],target=names[2],profile_ref='goal'),dict(id='west_pair',predicate='on_released',subject=names[1],target=names[3],profile_ref='goal')]
        task=dict(references=[reference],goal=dict(conditions=conditions))
        structures={'source':dict(native_goal_nodes=[dict(id='place',predicate='on_released',subject_role='item',target_role='support')])}
        profile=dict(source_refs=['source:item_g0'],support_geom='support_g0',wall_geoms=['item_g0'],joint_ref='item_joint0',benchmark_goal=dict(joint_refs=['item_joint0'],target=[.2],threshold_l2=.01),source_joint_couplings=[dict(joint1='item_joint0',joint2='item_joint0',polycoef=[0,1,0,0,0])],process_profile='process',support_tolerance_m=.002,aperture_role='subject',metadata='item_g0')
        profiles={'goal':profile,'process':dict(source_refs=['source:process'],pusher_geoms=['gripper0_hand_collision'],allowed_support_geoms=['support_g0'])}
        return task,structures,assets,profiles

    def test_shared_goal_and_process_profiles_preserve_explicit_pairs(self):
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles,condition_profile
        task,structures,assets,profiles=self.repeated();before=copy.deepcopy(profiles)
        bound=bind_condition_profiles(task,structures,assets,profiles)
        for condition,want in zip(task['goal']['conditions'],['south_support_g0','east_support_g0']):
            p=condition_profile(bound,condition)
            self.assertEqual(p['support_geom'],want)
            self.assertEqual(p['wall_geoms'],[condition['subject']+'_g0'])
            self.assertEqual(p['joint_ref'],condition['subject']+'_joint0')
            self.assertEqual(p['benchmark_goal']['joint_refs'],[condition['subject']+'_joint0'])
            self.assertEqual(condition_profile(bound,condition,ref='process')['allowed_support_geoms'],[want])
            self.assertEqual(condition_profile(bound,condition,ref='process')['pusher_geoms'],['gripper0_hand_collision'])
            self.assertEqual(p['source_refs'],['source:item_g0']);self.assertEqual(p['metadata'],'item_g0')
            self.assertEqual(p['support_tolerance_m'],.002);self.assertEqual(p['aperture_role'],'subject')
        self.assertEqual(profiles,before)
        self.assertEqual(condition_profile(profiles,task['goal']['conditions'][0]),profiles['goal'])

    def test_stack_chain_binds_nonendpoint_support_via_actual_lower_condition(self):
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles,condition_profile
        assets=[dict(entity=name,native_binding=dict(body='{entity}_main',joints=['{entity}_joint0'],sites=[],geoms=['{entity}_g0'])) for name in ['cap_cube','middle_cube','base_cube']]
        task=dict(references=[dict(structure_id='stack',role_bindings=[dict(role=role,entities=[name]) for role,name in zip('abc',['cap_cube','middle_cube','base_cube'])])],goal=dict(conditions=[dict(id='top',predicate='stack_stable',subject='cap_cube',target='middle_cube',profile_ref='top'),dict(id='base',predicate='stack_stable',subject='middle_cube',target='base_cube',profile_ref='base')]))
        structures={'stack':dict(native_goal_nodes=[dict(id='upper',predicate='stack_stable',subject_role='a',target_role='b'),dict(id='lower',predicate='stack_stable',subject_role='b',target_role='c')])}
        profiles={'top':dict(support_geom='b_g0',base_support_geom='c_g0',source_refs=['source']), 'base':dict(support_geom='c_g0',base_support_geom='table_collision',source_refs=['source'])}
        bound=bind_condition_profiles(task,structures,assets,profiles)
        self.assertEqual(condition_profile(bound,task['goal']['conditions'][0])['base_support_geom'],'base_cube_g0')
        self.assertEqual(condition_profile(bound,task['goal']['conditions'][1])['base_support_geom'],'table_collision')

    def test_real_preserved_stack_and_insertion_configs_resolve_actual_names(self):
        from task_generator.config import resolve_bindings
        root=Path('.test-temp/layout-six-v2/model-output/raw');catalog_path=Path('.test-temp/active163-native.json')
        if not root.is_dir() or not catalog_path.exists():self.skipTest('local model evidence not distributed')
        catalog=json.loads(catalog_path.read_text())
        for case in ('batch-1-1','batch-1-3'):
            config=json.loads((root/(case+'.resolve.raw.json')).read_text())['config'];before=copy.deepcopy(config)
            resolved=resolve_bindings(config,catalog,mode='calibration')
            for condition in config['definition']['goal']['conditions']:
                p=resolved['profiles'][condition['profile_ref']]
                subject=condition['subject'];target=condition['target'].split('.')[0]
                if case=='batch-1-1':self.assertEqual(p['support_geom'],target+'_g0')
                else:
                    self.assertEqual(p['shaft_geom'],target+'_g0')
                    self.assertEqual(p['wall_geoms'],[subject+'_g'+str(i) for i in range(4)])
            self.assertEqual(config,before)

    def test_shared_articulation_templates_keep_independent_coordinates(self):
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles,condition_profile
        task,structures,assets,_=self.repeated()
        for c in task['goal']['conditions']:c.update(predicate='joint_in_state',target=None)
        structures['source']['native_goal_nodes']=[dict(id='turn',predicate='joint_in_state',subject_role='item')]
        source=dict(source_refs=['source'],joint_ref='{entity}_joint0',benchmark_goal=dict(joint_refs=['{entity}_joint0'],target=[.7],threshold_l2=.01),source_joint_couplings=[dict(joint1='{entity}_joint0',joint2='{entity}_passive',polycoef=[0,1,0,0,0])])
        bound=bind_condition_profiles(task,structures,assets,{'goal':source})
        for c in task['goal']['conditions']:
            p=condition_profile(bound,c)
            self.assertEqual(p['joint_ref'],c['subject']+'_joint0')
            self.assertEqual(p['benchmark_goal']['joint_refs'],[c['subject']+'_joint0'])
            self.assertEqual(p['source_joint_couplings'][0]['joint2'],c['subject']+'_passive')
        self.assertEqual(bound['goal']['joint_ref'],'{entity}_joint0')
        self.assertEqual(source['joint_ref'],'{entity}_joint0')

    def test_native_stack_lookup_uses_shared_profile_condition_view(self):
        from types import SimpleNamespace
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles
        from runtime_plugins.tg_generated_env.stack_push import verify_native_stack_supports
        task,structures,assets,_=self.repeated()
        for c in task['goal']['conditions']:c['predicate']='stack_stable'
        structures['source']['native_goal_nodes'][0]['predicate']='stack_stable'
        bound=bind_condition_profiles(task,structures,assets,{'goal':dict(source_refs=['source'],support_geom='support_g0',base_support_geom='table_collision')})
        bodies={a['entity']+'_main':i+1 for i,a in enumerate(assets)}
        geoms={a['entity']+'_g0':i for i,a in enumerate(assets)};geoms['table_collision']=4
        model=SimpleNamespace(nbody=5,ngeom=5,body_parentid=[0]*5,geom_bodyid=[1,2,3,4,0],geom_contype=[1]*5,geom_conaffinity=[1]*5,geom_type=[6]*5,body_weldid=[0,1,2,3,4])
        wrapper=SimpleNamespace(_model=model,body_name2id=bodies.__getitem__,geom_name2id=geoms.__getitem__)
        env=SimpleNamespace(sim=SimpleNamespace(model=wrapper),get_object=lambda entity:SimpleNamespace(root_body=entity+'_main'))
        verify_native_stack_supports(env,task['goal']['conditions'],bound)

    def test_explicit_entity_templates_expand_once_when_instance_names_swap_roles(self):
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles,condition_profile
        assets=[dict(entity=name,native_binding=dict(body='{entity}_main',joints=['{entity}_joint0','{entity}_passive'],sites=[],geoms=['{entity}_g0'])) for name in ('a','b')]
        c=dict(id='turn',predicate='joint_in_state',subject='b',target=None,profile_ref='goal')
        task=dict(references=[dict(structure_id='source',role_bindings=[dict(role='a',entities=['b']),dict(role='b',entities=['a'])])],goal=dict(conditions=[c]))
        structures={'source':dict(native_goal_nodes=[dict(id='turn',predicate='joint_in_state',subject_role='a')])}
        profiles={'goal':dict(source_refs=['source'],joint_ref='{entity}_joint0',benchmark_goal=dict(joint_refs=['{entity}_joint0'],target=[.2],threshold_l2=.01),source_joint_couplings=[dict(joint1='{entity}_joint0',joint2='{entity}_passive',polycoef=[0,1,0,0,0])],process_profile='process'), 'process':dict(source_refs=['source'],pusher_geoms=['{entity}_g0'],allowed_support_geoms=['b_g0'])}
        bound=bind_condition_profiles(task,structures,assets,profiles);p=condition_profile(bound,c)
        self.assertEqual(p['joint_ref'],'b_joint0')
        self.assertEqual(p['benchmark_goal']['joint_refs'],['b_joint0'])
        self.assertEqual(p['source_joint_couplings'][0]['joint1'],'b_joint0')
        self.assertEqual(p['source_joint_couplings'][0]['joint2'],'b_passive')
        process=condition_profile(bound,c,ref='process')
        self.assertEqual(process['pusher_geoms'],['b_g0'])
        self.assertEqual(process['allowed_support_geoms'],['a_g0'])

    def test_physics_step_push_monitors_read_the_condition_process_view(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from runtime_plugins.tg_generated_env.profile_binding import bind_condition_profiles
        from runtime_plugins.tg_generated_env.native_domain import register_native_problem
        from task_generator.goals import PushMonitor
        task,structures,assets,profiles=self.repeated()
        for c in task['goal']['conditions']:c['predicate']='pushed_to_region'
        structures['source']['native_goal_nodes'][0]['predicate']='pushed_to_region'
        profiles={'goal':dict(source_refs=['source'],process_profile='process'), 'process':dict(source_refs=['source'],pusher_geoms=['{entity}_g0'])}
        bound=bind_condition_profiles(task,structures,assets,profiles)
        base=SimpleNamespace(__name__='libero.envs.bddl_base_domain',TASK_MAPPING={'libero_tabletop_manipulation':object},register_problem=lambda cls:None)
        # Only the unavailable LIBERO module loading is substituted. The
        # generated class's real monitor method and real PushMonitor run below.
        with patch('runtime_plugins.tg_generated_env.native_domain.importlib.import_module',side_effect=lambda name:base if name.endswith('bddl_base_domain') else SimpleNamespace()):
            cls=register_native_problem()
        env=object.__new__(cls);env._tg=dict(config=dict(definition=task),profiles=bound)
        env._tg_push={c['id']:PushMonitor(support_height_m=.9,max_lift_m=.01) for c in task['goal']['conditions']}
        def measured_sample(entry,subject,profile):
            return dict(bottom_height_m=.9,grasped=False,contact_push=profile['pusher_geoms']==[subject+'_g0']),{}
        # Native contact measurement is the unavailable simulator boundary.
        with patch('runtime_plugins.tg_generated_env.stack_push.native_push_sample',side_effect=measured_sample):env._observe_push_monitors()
        self.assertTrue(all(monitor.valid for monitor in env._tg_push.values()))
