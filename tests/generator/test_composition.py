import copy
import unittest
from runtime_plugins.tg_generated_env.composition import validate_mix_graph,condition_family


class GroundedMixTests(unittest.TestCase):
    def fixture(self):
        task=dict(family='Mix',references=[dict(role_bindings=[dict(role='stove',entities=['stove']),dict(role='vessel',entities=['pot'])])],goal=dict(mode='simultaneous_terminal',order_edges=[],conditions=[dict(id='on',predicate='joint_in_state',subject='stove',target=None,profile_ref='knob'),dict(id='place',predicate='on_released',subject='pot',target='stove.cook_region',profile_ref='placement')]))
        structure=dict(source_refs=['actual-source-task@locked'],operation_graph=dict(nodes=[dict(id='switch',family='F11a',roles=['stove']),dict(id='put',family='F02',roles=['vessel','stove'])],edges=[['switch','put']]),native_goal_nodes=[dict(id='switch',predicate='joint_in_state',subject_role='stove',target_role=None),dict(id='put',predicate='on_released',subject_role='vessel',target_role='stove',target_part='cook_region')],goal_mode='simultaneous_terminal',goal_order_edges=[])
        profiles=dict(knob=dict(mechanism='rotary_knob'),placement={})
        return task,structure,profiles
    def test_source_graph_and_roles_determine_mixed_cores(self):
        task,structure,profiles=self.fixture();result=validate_mix_graph(task,structure,profiles)
        self.assertEqual(result,{'on':'F11a','place':'F02'})
    def test_omitted_core_changed_part_and_invented_edges_rejected(self):
        for change in ('drop','part','edge'):
            task,structure,profiles=self.fixture()
            if change=='drop':task['goal']['conditions'].pop()
            if change=='part':task['goal']['conditions'][1]['target']='stove.unbound_surface'
            if change=='edge':task['goal']['order_edges']=[['on','place']]
            with self.assertRaises(ValueError):validate_mix_graph(task,structure,profiles)
    def test_hinge_is_not_an_implicit_knob_core(self):
        task,structure,profiles=self.fixture();profiles['knob']['mechanism']='hinged_door'
        with self.assertRaisesRegex(ValueError,'family'):validate_mix_graph(task,structure,profiles)

    def test_explicit_workspace_target_preserves_push_core(self):
        task,structure,profiles=self.fixture()
        task['goal']['conditions'][1].update(predicate='pushed_to_region',target='workspace.push_region')
        structure['operation_graph']['nodes'][1].update(family='F05',roles=['vessel'])
        structure['native_goal_nodes'][1]=dict(id='put',predicate='pushed_to_region',subject_role='vessel',target_workspace_region='push_region')
        self.assertEqual(validate_mix_graph(task,structure,profiles),{'on':'F11a','place':'F05'})
        task['goal']['conditions'][1]['target']='workspace.different'
        with self.assertRaises(ValueError):validate_mix_graph(task,structure,profiles)

    def test_source_goal_order_is_validated_as_a_dag(self):
        task,structure,profiles=self.fixture()
        structure['goal_order_edges']=[['missing','put']]
        with self.assertRaises(ValueError):validate_mix_graph(task,structure,profiles)

class MixCompilerTests(unittest.TestCase):
    def fixture(self):
        from tests.generator.test_articulated_bindings import ArticulatedCompilerTests
        config,catalog=ArticulatedCompilerTests().fixture('F11a');task=config['definition'];task['family']='Mix'
        ref=task['references'][0];ref['role_bindings']=[dict(role='stove',entities=['can']),dict(role='vessel',entities=['basket'])]
        task['goal']['conditions']=[dict(id='on',predicate='joint_in_state',subject='can',target=None,profile_ref=task['goal']['conditions'][0]['profile_ref']),dict(id='place',predicate='on_released',subject='basket',target='can',profile_ref='goal:placement')]
        _,structure,_=GroundedMixTests().fixture();structure.update(family='Mix',roles=['stove','vessel'],predicates=['joint_in_state','on_released'],max_conditions=2)
        structure['native_goal_nodes'][1].pop('target_part')
        catalog['structures'][ref['structure_id']]=structure
        catalog['profiles']['goal:placement']=dict(source_refs=['source@locked'],calibration_status='calibrated',calibration_refs=['fixture-only'])
        asset=catalog['assets'][config['asset_bindings'][1]['manifest_id']];asset.pop('scalar_joints');asset['native_kind']='object';asset['native_binding']['joints']=['{entity}_joint0'];config['initialization_parameters'][1]['joints']=[]
        return config,catalog
    def test_compiles_complete_grounded_mix_and_rejects_omission(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture()
        with tempfile.TemporaryDirectory() as tmp:self.assertEqual(build(config,Path(tmp)/'build',catalog)['schema_version'],'build_manifest_v1')
        config['definition']['goal']['conditions'].pop()
        with self.assertRaises(ValueError):resolve_bindings(config,catalog)

class NativePartCompilationTests(unittest.TestCase):
    def test_source_site_target_is_materialized_in_native_regions(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        config,catalog=MixCompilerTests().fixture();target=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        target['native_binding']['sites']=['{entity}_cook_region'];target['native_parts']={'cook_region':dict(kind='site',name='{entity}_cook_region')}
        config['definition']['goal']['conditions'][1]['target']='can.cook_region'
        catalog['structures'][config['definition']['references'][0]['structure_id']]['native_goal_nodes'][1]['target_part']='cook_region'
        with tempfile.TemporaryDirectory() as tmp:
            manifest=build(config,Path(tmp)/'build',catalog)
            text=Path(next(x['path'] for x in manifest['native_files'] if x['path'].endswith('.bddl'))).read_text()
            self.assertIn('(cook_region (:target can))',text)
