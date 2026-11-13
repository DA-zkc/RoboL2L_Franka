import tempfile
import unittest
from pathlib import Path
from task_generator import acceptance_runtime
from task_proposer.artifacts import seal

class AcceptanceRuntimeTests(unittest.TestCase):
    def test_different_code_snapshots_are_rejected_before_native_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();bindings={}
            for name in ('a','b'):
                code=seal(root,dict(code_sha256=name))
                lock=seal(root,dict(code_manifest=code,mode='production',gpu='4'))
                bindings[name]=dict(compile_runtime_ref=lock,verification_policy_ref=seal(root,{}),resource='gpu4')
            with self.assertRaisesRegex(ValueError,'same frozen code'):
                acceptance_runtime.validate_runtime_bindings(bindings,{'gpu4':dict(gpu='4',slots=2)})

    def test_gpu_binding_cannot_overwrite_declared_resource(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();code=seal(root,dict(code_sha256='same'))
            lock=seal(root,dict(code_manifest=code,mode='production',gpu='7'))
            bindings={'a':dict(compile_runtime_ref=lock,verification_policy_ref=seal(root,{}),resource='gpu4')}
            with self.assertRaisesRegex(ValueError,'GPU'):
                acceptance_runtime.validate_runtime_bindings(bindings,{'gpu4':dict(gpu='4',slots=2)})

    def test_pending_calibration_does_not_block_ready_runtime_bindings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();code=seal(root,dict(code_sha256='same'))
            lock=seal(root,dict(code_manifest=code,mode='production',gpu='4'))
            ready=dict(compile_runtime_ref=lock,verification_policy_ref=seal(root,{}),resource='gpu4')
            bindings={'ready':ready,'pending':dict(status='awaiting_calibration',reason='scope_not_measured',resource='gpu4')}
            available,pending=acceptance_runtime.partition_runtime_bindings(bindings)
            self.assertEqual(set(available),{'ready'});self.assertEqual(set(pending),{'pending'})
            self.assertEqual(acceptance_runtime.validate_runtime_bindings(available,{'gpu4':dict(gpu='4',slots=2)}),'same')

    def test_all_pending_matrix_reports_every_family_without_native_work(self):
        import json
        from task_proposer.artifacts import read_ref
        from task_proposer.contracts import FAMILIES
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();cases=[];bindings={}
            source=Path(__file__).resolve().parents[2]/'catalogs/unified/reference-configs'
            for family in sorted(FAMILIES):
                config=json.loads((source/(family+'.json')).read_text())
                cases.append(dict(case_id=family,family=family,config_ref=seal(root/'configs',config)))
                bindings[family]=dict(status='awaiting_calibration',reason='no_measured_scope',resource='gpu4')
            matrix=seal(root,dict(cases=cases))
            result=read_ref(acceptance_runtime.run_qualification_matrix(matrix,
                dict(artifact_root=str(root),cases=bindings,resources={'gpu4':dict(gpu='4',slots=2)},source_code_sha256='same'),
                output=root/'report'))
            self.assertEqual(result['status'],'incomplete')
            self.assertEqual({case['family'] for case in result['cases']},FAMILIES)
            self.assertTrue(all(case['status']=='pending' and not case['qualified'] for case in result['cases']))
            self.assertEqual(result['jobs'],[])
            self.assertFalse(result['training_started'])
