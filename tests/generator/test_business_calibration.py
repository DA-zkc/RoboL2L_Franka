import copy,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from task_proposer.artifacts import seal,read_ref
from tests.generator.test_calibration_variants import CalibrationVariantTests
from tests.generator.test_catalog_projection import synthetic_ready_control

class BusinessCalibrationTests(unittest.TestCase):
    def test_partial_scope_uses_common_single_slot_runner_and_only_real_returned_promotion(self):
        from task_generator.business_calibration import run_business_calibration
        config,inputs=CalibrationVariantTests().fixture();catalog,annotations,_=synthetic_ready_control()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cat=seal(root,catalog);ann=seal(root,annotations);runtime=seal(root,dict(mode='calibration',catalog=cat,gpu=2,egl_device_id=2));protocol=seal(root,{'preflight_seed':1001});campaign=seal(root,{'unseen_seeds':[66,67],'dev_seeds':[51]});closure=seal(root,{'original':'registration'});calls=[]
            def actual_driver(matrix,cases,artifact_root,**kwargs):
                self.assertEqual(read_ref(kwargs['protocol_ref'])['preflight_seed'],1002);calls.append((matrix,cases,kwargs));self.assertEqual(len(cases),2);self.assertEqual(kwargs['slots'],1);self.assertEqual(kwargs['resources'],{'business':1});self.assertTrue(kwargs['resume']);kwargs['heartbeat']()
                values=list(cases.values());self.assertNotEqual(values[0]['config']['initialization_parameters'],values[1]['config']['initialization_parameters'])
                self.assertTrue(all(set(v['excluded_seeds'])=={51,66,67,90,1001} for v in values))
                prepared=seal(root,{'actual_prepared_stub':True});calibration=seal(root,{'actual_calibration_stub':True})
                promotion=dict(catalog_ref=cat,annotations_ref=ann,promotion_receipt_ref=seal(root,{'actual_promotion_stub':True}),calibration_ref=calibration)
                return dict(status='pass',promotions=[promotion],results=[dict(case_id='scope:calibration_scope',status='pass',policies={key:prepared for key in cases})])
            policy=seal(root,{'actual_policy_stub':True});beats=[]
            with patch('task_generator.native_worker.verify_runtime',side_effect=lambda ref,r:read_ref(ref,r)),patch('task_generator.native_worker.NativeCompileCallback'),patch('task_generator.config.resolve_bindings'),patch('task_generator.calibration_driver.run_calibration_matrix',side_effect=actual_driver),patch('task_generator.calibration_handoff.production_policy',return_value=policy) as policy_builder:
                result=run_business_calibration(config_ref=seal(root,config),catalog_ref=cat,annotations_ref=ann,compile_runtime_ref=runtime,protocol_ref=protocol,registration_closure=closure,evaluation_campaign=campaign,selection_rng_seed=4,excluded_seeds=[90,1001],artifact_root=root,output=root/'run',store=None,heartbeat=lambda:beats.append(1))
            self.assertEqual(result['status'],'pass');self.assertFalse(result['qualified']);self.assertEqual(result['promoted_refs']['policy_refs'],[policy]);self.assertEqual(read_ref(result['promoted_refs']['compile_runtime_ref'])['mode'],'production');self.assertTrue(beats);policy_builder.assert_called_once()
    def test_missing_real_calibration_never_creates_production_binding(self):
        from task_generator.business_calibration import run_business_calibration
        config,inputs=CalibrationVariantTests().fixture();catalog,annotations,_=synthetic_ready_control()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cat=seal(root,catalog);runtime=seal(root,{'mode':'calibration','catalog':cat})
            with patch('task_generator.native_worker.verify_runtime',side_effect=lambda ref,r:read_ref(ref,r)),patch('task_generator.native_worker.NativeCompileCallback'),patch('task_generator.config.resolve_bindings'),patch('task_generator.calibration_driver.run_calibration_matrix',return_value={'status':'pending','promotions':[],'results':[]}),patch('task_generator.calibration_handoff.production_policy') as policy:
                result=run_business_calibration(config_ref=seal(root,config),catalog_ref=cat,annotations_ref=seal(root,annotations),compile_runtime_ref=runtime,protocol_ref=seal(root,{'preflight_seed':1001}),registration_closure=seal(root,{}),evaluation_campaign=seal(root,{'unseen_seeds':[66]}),selection_rng_seed=4,artifact_root=root,output=root/'run',store=None)
            self.assertEqual(result['status'],'pending');self.assertNotIn('promoted_refs',result);policy.assert_not_called()
