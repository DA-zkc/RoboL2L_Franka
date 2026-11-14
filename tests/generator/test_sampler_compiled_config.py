import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from task_proposer.artifacts import seal,file_ref
from task_generator.native_verifier import NativeVerifierCallbacks

class CompiledSamplingConfigTests(unittest.TestCase):
    def test_sampling_uses_exact_compiled_bytes_with_same_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'definition':{'task_id':'test'},'value':1}
            original=seal(root,config);compiled=root/'compiled.json';compiled.write_text(json.dumps(config,indent=2))
            self.assertNotEqual(original['sha256'],file_ref(compiled)['sha256'])
            job=dict(config=config,config_ref=original,build_manifest=seal(root,dict(config=file_ref(compiled))))
            callback=NativeVerifierCallbacks.__new__(NativeVerifierCallbacks);callback.root=root;callback.policy_ref=seal(root,dict(registration_closure={}))
            with patch('task_generator.native_registration.load_registration',return_value=SimpleNamespace(verify_reopen=None)),patch('task_generator.initial_state_diversity.registration_state_resolution',return_value={}):
                self.assertEqual(callback.sampling_options(job)['config_ref'],file_ref(compiled))
                job['config']={'changed':True}
                with self.assertRaisesRegex(ValueError,'compiled'):callback.sampling_options(job)

    def test_seed_report_and_state_receipt_use_compiled_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'definition':{'task_id':'task'},'value':1}
            original=seal(root,config);compiled=root/'compiled.json';compiled.write_text(json.dumps(config,indent=2));compiled_ref=file_ref(compiled)
            job=dict(task_id='task',config=config,config_ref=original,build_manifest=seal(root,dict(config=compiled_ref)))
            callback=NativeVerifierCallbacks.__new__(NativeVerifierCallbacks);callback.root=root
            callback.policy_ref=seal(root,dict(evaluation_campaign=seal(root,dict(unseen_seeds=[99])),excluded_eval_seeds=[99],excluded_seeds=[]))
            report=dict(schema_version='verifier_report_v1',example_only=False,task_id='task',config_hash=compiled_ref['sha256'],scope='seed',seed=2,status='unknown',checks=[dict(check_id='oracle.local_approach',status='unknown',required=True,profile_ref='verify:source',measurements=[],evidence_refs=[],reason='Native finite-search miss')],evidence_scope='necessary_conditions_and_local_witnesses_only')
            report_ref=seal(root,report);snapshot=seal(root,dict(actual='state'))
            with patch.object(callback,'_dispatch',return_value=dict(report=report_ref,entry_snapshot=snapshot)):
                self.assertEqual(callback.verify_seed(job,2,lambda:None),report_ref)
                self.assertEqual(callback.seed_initial_state(job,2,lambda:None),snapshot)
            wrong=seal(root,dict(report,config_hash=original['sha256']))
            with patch.object(callback,'_dispatch',return_value=dict(report=wrong,entry_snapshot=snapshot)):
                with self.assertRaisesRegex(ValueError,'identity mismatch'):callback.verify_seed(job,2,lambda:None)
                with self.assertRaisesRegex(ValueError,'identity mismatch'):callback.seed_initial_state(job,2,lambda:None)
