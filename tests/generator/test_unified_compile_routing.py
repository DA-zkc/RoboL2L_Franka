import copy
import unittest
import tests.generator.test_composition as composition_fixtures
from tests.generator.test_config import fixture
from task_generator.config import resolve_bindings
from task_generator.native_serial_compile import validate_query_purity
from task_generator.importers.native_check import FIELDS

class UnifiedCompileRoutingTests(unittest.TestCase):
    def test_initial_success_is_seed_fact_not_compile_failure(self):
        fields={key:0 for key in FIELDS}
        result=validate_query_purity([0],[0],fields,fields,2,2,[True]*20)
        self.assertEqual(result['initial_success'],True)

    def test_background_is_bound_without_becoming_goal_core(self):
        config,catalog=fixture()
        task=config['definition'];background=copy.deepcopy(task['entities'][0]);background.update(id='background',role='distractor');task['entities'].append(background)
        binding=copy.deepcopy(config['asset_bindings'][0]);binding['entity']='background';config['asset_bindings'].append(binding)
        initial=copy.deepcopy(config['initialization_parameters'][0]);initial['entity']='background';config['initialization_parameters'].append(initial)
        resolved=resolve_bindings(config,catalog)
        self.assertEqual(len(resolved['binding_map']),3)
        self.assertEqual(len(resolved['condition_families']),1)

    def test_composition_can_repeat_grounded_stage_with_explicit_pairs(self):
        config,catalog=composition_fixtures.MixCompilerTests().fixture();task=config['definition']
        task['references'][0]['source_refs']=catalog['structures'][task['references'][0]['structure_id']]['source_refs']
        ref=task['references'][0]
        task['composition']=dict(schema_version='task_composition_v1',stages=[dict(stage_id=id,family=family,source_structure_id=ref['structure_id'],source_operation_id=operation,role_bindings=ref['role_bindings'],condition_ids=[condition],change_reason='Retain grounded source stage') for id,family,operation,condition in [('turn','F11a','switch','on'),('put','F02','put','place')]],dependencies=[dict(before='turn',after='put',basis_ref=ref['source_refs'][0])])
        self.assertEqual(resolve_bindings(config,catalog)['condition_families'],{'on':'F11a','place':'F02'})
        task['composition']['stages'][1]['source_operation_id']='invented'
        with self.assertRaises(ValueError):resolve_bindings(config,catalog)

class ProjectionCompositionTests(unittest.TestCase):
    def test_approved_explicit_composition_reaches_generator_unchanged(self):
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_generator_inputs
        native,annotations,task=synthetic_ready_control(multiple=True)
        node=next(iter(annotations['structures'].values()))['structure']['operation_graph']['nodes'][0]['id']
        ref=task['references'][0]
        task['composition']=dict(schema_version='task_composition_v1',stages=[dict(stage_id='both',family='F01',source_structure_id=ref['structure_id'],source_operation_id=node,role_bindings=ref['role_bindings'],condition_ids=[c['id'] for c in task['goal']['conditions']],change_reason='Repeat source operation for two named objects')],dependencies=[])
        result=project_generator_inputs(task,native,annotations)
        self.assertEqual(result['status'],'projected',result['diagnostics'])
        self.assertEqual(result['generator_inputs']['approved_task'],task)
        task['composition']['stages'][0]['source_operation_id']='invented'
        self.assertEqual(project_generator_inputs(task,native,annotations)['status'],'skip')

class CompositionIdentityTests(unittest.TestCase):
    def test_dependency_changes_identity_but_stage_renaming_does_not(self):
        from task_proposer.identity import task_identity
        config,_=composition_fixtures.MixCompilerTests().fixture();task=config['definition'];reference=task['references'][0]
        task['composition']=dict(schema_version='task_composition_v1',stages=[dict(stage_id=key,family=family,source_structure_id=reference['structure_id'],source_operation_id=operation,role_bindings=reference['role_bindings'],condition_ids=[condition],change_reason='source') for key,family,operation,condition in [('a','F11a','switch','on'),('b','F02','put','place')]],dependencies=[])
        original=task_identity(task)['proposal_fingerprint']
        task['composition']['dependencies']=[dict(before='a',after='b',basis_ref='source')]
        ordered=task_identity(task)['proposal_fingerprint']
        self.assertNotEqual(original,ordered)
        task['composition']['stages'][0]['stage_id']='renamed';task['composition']['dependencies'][0]['before']='renamed'
        self.assertEqual(ordered,task_identity(task)['proposal_fingerprint'])

class ExplicitPairingTests(unittest.TestCase):
    def test_multiple_pairs_are_not_cartesian_and_no_entity_is_dropped(self):
        from pathlib import Path
        import tempfile,json
        from task_generator.compiler import build
        for count in (1,3,6):
            config,catalog=fixture('F03');task=config['definition'];reference=task['references'][0]
            source=catalog['structures'][reference['structure_id']]
            reference['source_refs']=source['source_refs']
            source.update(operation_graph=dict(nodes=[dict(id='place',family='F03',roles=['can','basket'])],edges=[]),native_goal_nodes=[dict(id='place',predicate='inside_released',subject_role='can',target_role='basket')])
            templates=copy.deepcopy(config);task['entities']=[];task['goal']['conditions']=[];task['scene']['relations']=[];config['asset_bindings']=[];config['initialization_parameters']=[]
            reference['role_bindings']=[dict(role=role,entities=[f'{role}_{i}' for i in range(count)]) for role in ('can','basket')]
            for i in range(count):
                for index,role in enumerate(('can','basket')):
                    name=f'{role}_{i}';entity=copy.deepcopy(templates['definition']['entities'][index]);entity['id']=name;task['entities'].append(entity)
                    binding=copy.deepcopy(templates['asset_bindings'][index]);binding['entity']=name;config['asset_bindings'].append(binding)
                    initial=copy.deepcopy(templates['initialization_parameters'][index]);initial['entity']=name;config['initialization_parameters'].append(initial)
                    task['scene']['relations'].append(dict(kind='on',subject=name,target='workspace.table'))
                task['goal']['conditions'].append(dict(templates['definition']['goal']['conditions'][0],id=f'pair_{i}',subject=f'can_{i}',target=f'basket_{i}'))
            task['composition']=dict(schema_version='task_composition_v1',stages=[dict(stage_id='places',family='F03',source_structure_id=reference['structure_id'],source_operation_id='place',role_bindings=reference['role_bindings'],condition_ids=[c['id'] for c in task['goal']['conditions']],change_reason='Explicit independently paired repeated source operation')],dependencies=[])
            with self.subTest(count=count),tempfile.TemporaryDirectory() as tmp:
                manifest=build(config,Path(tmp)/'build',catalog)
                descriptor=json.loads((Path(tmp)/'build/native-task.json').read_text())
                self.assertEqual(len(manifest['binding_map']),2*count)
                from task_proposer.identity import task_identity
                renamed=copy.deepcopy(task);names={e['id']:'renamed_'+str(2*count-i) for i,e in enumerate(task['entities'])}
                for entity in renamed['entities']:entity['id']=names[entity['id']]
                for r in renamed['scene']['relations']:r['subject']=names[r['subject']]
                for c in renamed['goal']['conditions']:c['subject']=names[c['subject']];c['target']=names[c['target']]
                for reference in renamed['references']:
                    for row in reference['role_bindings']:row['entities']=[names[e] for e in row['entities']]
                # deepcopy preserves the shared role binding list used by the stage.
                self.assertEqual(task_identity(task)['proposal_fingerprint'],task_identity(renamed)['proposal_fingerprint'])
                self.assertEqual(descriptor['config']['definition']['goal']['conditions'],task['goal']['conditions'])


class CalibrationFlagIdentityTests(unittest.TestCase):
    def test_enabled_flag_is_not_physics_or_checker_identity(self):
        from task_generator.compiler import _physical
        self.assertEqual(_physical(dict(enabled=False,size=[1,2,3])),_physical(dict(enabled=True,size=[1,2,3])))
        self.assertNotEqual(_physical(dict(enabled=True,size=[1,2,3])),_physical(dict(enabled=True,size=[1,2,4])))
