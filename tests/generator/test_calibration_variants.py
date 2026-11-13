import copy,json,unittest
from tests.generator.test_catalog_projection import ROOT,synthetic_ready_control
from task_generator.catalog_projection import project_generator_inputs

class CalibrationVariantTests(unittest.TestCase):
    def fixture(self):
        n,a,t=synthetic_ready_control();inputs=project_generator_inputs(t,n,a,mode='calibration')['generator_inputs']
        config=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-config.json').read_text());config['initialization_parameters'][0]['rotation_radius_rad']=.01;config['parameter_sources'][0]['json_pointer']='/initialization_parameters/0'
        return config,inputs
    def test_layout_changes_but_every_operation_asset_goal_and_original_stays_exact(self):
        from task_generator.calibration_variants import derive_calibration_variant
        config,inputs=self.fixture();before=copy.deepcopy(config);result=derive_calibration_variant(config,inputs)
        self.assertEqual(result['status'],'derived');variant=result['config']
        self.assertEqual(config,before);self.assertNotEqual(config['initialization_parameters'],variant['initialization_parameters'])
        expected=copy.deepcopy(config['definition']);expected['task_id']=variant['definition']['task_id'];self.assertEqual(variant['definition'],expected)
        self.assertEqual(variant['asset_bindings'],config['asset_bindings']);self.assertEqual(variant['parameter_sources'],config['parameter_sources'])
        self.assertEqual(variant['checker_profile'],config['checker_profile']);self.assertFalse(result['qualified'])
    def test_no_nonzero_shared_hard_domain_returns_unavailable_without_inventing_range(self):
        from task_generator.calibration_variants import derive_calibration_variant
        config,inputs=self.fixture();position=config['initialization_parameters'][0]['position_m']
        for profile in inputs['profiles']:
            for domain in profile['parameter_domains']:
                if domain['field']=='position_m':domain['lower']=position.copy();domain['upper']=position.copy()
        result=derive_calibration_variant(config,inputs);self.assertEqual(result['status'],'unavailable');self.assertFalse(result['product_unsupported'])
    def test_open_domain_uses_existing_source_radius_and_does_not_create_a_bound(self):
        from task_generator.calibration_variants import derive_calibration_variant
        config,inputs=self.fixture()
        for profile in inputs['profiles']:
            for domain in profile['parameter_domains']:
                if domain['field']=='position_m':domain.update(lower=[None,None,None],upper=[None,None,None],open_bound_basis='Actual source workspace has no hard placement bound.')
        before=copy.deepcopy(inputs);result=derive_calibration_variant(config,inputs)
        self.assertEqual(result['status'],'derived');self.assertEqual(inputs,before)
    def test_candidate_validation_failure_tries_remaining_source_options(self):
        from unittest.mock import patch
        from task_generator.calibration_variants import derive_calibration_variant
        from task_proposer.bindings import validate_resolution
        config,inputs=self.fixture();calls=[]
        def validate(value,bound,**kwargs):
            calls.append(value['config'])
            if len(calls)==2:raise ValueError('source pose coupling rejects first candidate')
            return validate_resolution(value,bound,**kwargs)
        with patch('task_generator.calibration_variants.validate_resolution',side_effect=validate):
            result=derive_calibration_variant(config,inputs)
        self.assertEqual(result['status'],'derived');self.assertGreaterEqual(len(calls),3)
