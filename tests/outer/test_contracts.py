import copy
import json
from pathlib import Path
import unittest

from task_proposer.contracts import validate_document, parse_json, output_schema

FIXTURES = Path(__file__).parents[1] / 'fixtures' / 'outer'

def fixture(name):
    return json.loads((FIXTURES / name).read_text())

class ContractsTest(unittest.TestCase):
    def test_all_documentation_examples_validate(self):
        for path in FIXTURES.glob('*.json'):
            data = json.loads(path.read_text())
            with self.subTest(path=path.name):
                validate_document(data['schema_version'], data, allow_examples=True)

    def test_production_refuses_fixture_evidence(self):
        with self.assertRaises(ValueError):
            validate_document('delivery_v1', fixture('10-delivery.json'))

    def test_production_refuses_nested_example_tasks(self):
        data=fixture('03-proposals.json');data['example_only']=False
        with self.assertRaises(ValueError):validate_document('batch_v1',data)

    def test_three_different_bound_slots(self):
        data = fixture('01-inputs.json')
        data['task_space']['slots'][1]['family'] = data['task_space']['slots'][0]['family']
        with self.assertRaises(ValueError):
            validate_document('proposer_inputs_v1', data, allow_examples=True)

    def test_cold_start_unallocated_slots_are_valid(self):
        data = fixture('01-inputs.json')
        data['task_space']['slots'] = []
        validate_document('proposer_inputs_v1', data, allow_examples=True)

    def test_proposed_task_cannot_be_null(self):
        data = fixture('03-proposals.json')
        data['proposals'][0]['task'] = None
        with self.assertRaises(ValueError):
            validate_document('batch_v1', data, allow_examples=True)

    def test_required_unknown_cannot_be_called_pass(self):
        data = fixture('07-verifier-unknown.json')
        data['status'] = 'pass'
        with self.assertRaises(ValueError):
            validate_document('verifier_report_v1', data, allow_examples=True)

    def test_selected_seed_must_have_passed(self):
        data = fixture('08-seed-manifest.json')
        data['selected'][0]['seed'] = 1001
        with self.assertRaises(ValueError):
            validate_document('seed_manifest_v1', data, allow_examples=True)

    def test_hallucinated_asset_rejected(self):
        data = fixture('01-inputs.json')
        data['task_space']['assets'][0]['physical_definition_ref'] = 'made-up-profile'
        with self.assertRaises(ValueError):
            validate_document('proposer_inputs_v1', data, allow_examples=True)

    def test_nonfinite_and_duplicate_keys_rejected(self):
        for text in ['{"a": NaN}', '{"a":Infinity}', '{"a":1,"a":2}']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_json(text)

    def test_nested_nonfinite_numeric_config_rejected(self):
        data=fixture('05-generator-resolved.json')
        data['config']['initialization_parameters'][0]['position_m'][0]=float('nan')
        with self.assertRaises(ValueError):validate_document('generator_result_v1',data,allow_examples=True)

    def test_type_cannot_be_substituted(self):
        with self.assertRaises(ValueError):
            validate_document('batch_v1', fixture('10-delivery.json'), allow_examples=True)

    def test_prompt_schema_contains_only_transitive_output_dependencies(self):
        result=output_schema('coverage_v1')
        self.assertIn('Coverage',result['$defs']);self.assertIn('Gap',result['$defs'])
        self.assertNotIn('Delivery',result['$defs']);self.assertNotIn('TaskDefinition',result['$defs'])
        self.assertIn('TaskDefinition',output_schema('resolved_config_v1')['$defs'])

    def test_unknown_or_cyclic_source_operation_graph_is_rejected(self):
        for edges in ([['op1','invented']],[['op1','op1']]):
            data=fixture('01-inputs.json');data['task_space']['structures'][0]['operation_graph']['edges']=edges
            with self.subTest(edges=edges),self.assertRaises(ValueError):
                validate_document('proposer_inputs_v1',data,allow_examples=True)
