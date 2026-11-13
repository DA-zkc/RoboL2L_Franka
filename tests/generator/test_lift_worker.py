"""Offline contracts for private production native wiring; no scene/ready claim."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]

class ProductionWiringTests(unittest.TestCase):
    def api(self):
        import task_generator.lift_worker as api
        return api

    def test_new_callbacks_exist_without_native_import(self):
        api=self.api()
        self.assertTrue(all(callable(getattr(api.LiftWorkerCallbacks,k,None)) for k in ('prepare_verification','verify_seed','freeze')))
        result=subprocess.run([sys.executable,'-c','import sys; import task_generator.lift_worker; assert "mujoco" not in sys.modules; assert "robosuite" not in sys.modules'],cwd=ROOT,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_production_scope_rejects_calibration_and_other_asset(self):
        api=self.api();config=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-config.json').read_bytes())
        self.assertEqual(api.production_subject(config,calibration_only=False),'object')
        for kind in ('calibration','asset','two_goals','family'):
            with self.subTest(kind=kind):
                bad=copy.deepcopy(config)
                if kind=='asset':bad['definition']['entities'][0]['asset_ref']='asset:other'
                if kind=='two_goals':bad['definition']['goal']['conditions']*=2
                if kind=='family':bad['definition']['family']='F02'
                with self.assertRaises(ValueError):api.production_subject(bad,calibration_only=kind=='calibration')

    def test_helpers_are_new_locked_copies_with_explicit_production_gate(self):
        api=self.api()
        with tempfile.TemporaryDirectory() as d:
            manifest=api.materialize_helpers(ROOT,Path(d)/'helpers')
            self.assertEqual(manifest['mode'],'private_production_verification_v1')
            self.assertEqual(len(manifest['helpers']),6)
            for label,ref in manifest['helpers'].items():
                text=Path(ref['path']).read_text();compile(text,ref['path'],'exec')
                self.assertEqual(hashlib.sha256(Path(ref['path']).read_bytes()).hexdigest(),ref['sha256'])
                self.assertNotEqual(ref['path'],manifest['originals'][label]['path'])
            oracle=Path(manifest['helpers']['audit_lift_oracle.py']['path']).read_text()
            self.assertIn('production_subject',oracle)
            self.assertNotIn("require(env._tg['calibration_only'],'helper is not a production verifier')",oracle)
            self.assertNotIn("['calibration_only']=",oracle)
            self.assertTrue(manifest['adaptations'])
            self.assertEqual(api.verify_helpers(manifest),manifest)
            p=Path(manifest['helpers']['audit_lift_paths.py']['path']);p.write_text(p.read_text()+'\n')
            with self.assertRaises(ValueError):api.verify_helpers(manifest)

    def test_materialization_refuses_source_drift_before_writing(self):
        api=self.api()
        with tempfile.TemporaryDirectory() as d:
            fake=Path(d)/'source';(fake/'tests/integration').mkdir(parents=True)
            (fake/'tests/integration/audit_lift_oracle.py').write_text('# different\n')
            output=Path(d)/'out'
            with self.assertRaises(ValueError):api.materialize_helpers(fake,output)
            self.assertFalse(output.exists())

    def test_receipt_cannot_borrow_task_seed_or_status_only(self):
        api=self.api()
        request=dict(operation='seed',task_id='taskA',build_manifest={'path':'/a','sha256':'a'*64},config={'path':'/b','sha256':'b'*64},seed=7,policy={'path':'/p','sha256':'c'*64})
        result=dict(schema_version='private_lift_worker_result_v1',request=request,status='complete',qualified=False,profile_enabled=False,report={'status':'pass'})
        with self.assertRaises(ValueError):api.validate_result_identity(result,dict(request,seed=8))
        with self.assertRaises(ValueError):api.validate_result_identity(result,request)

    def test_serial_process_heartbeats_and_cleans_failed_child(self):
        api=self.api();beats=[]
        with tempfile.TemporaryDirectory() as d:
            code='import time; time.sleep(.06)'
            outcome=api.run_serial([sys.executable,'-c',code],cwd=d,env={},folder=Path(d)/'ok',heartbeat=lambda:beats.append(1),poll_seconds=.01)
            self.assertEqual(outcome['returncode'],0);self.assertGreaterEqual(len(beats),3)
            with self.assertRaises(ValueError):api.run_serial([sys.executable,'-c','raise SystemExit(3)'],cwd=d,env={},folder=Path(d)/'bad',heartbeat=lambda:None,poll_seconds=.01)
            self.assertEqual(json.loads((Path(d)/'bad/exit.json').read_text())['returncode'],3)

if __name__=='__main__':unittest.main()

class ProductionDecoderTests(unittest.TestCase):
    def test_production_run_rejects_calibration_schema(self):
        import task_generator.lift_production as prod
        with tempfile.TemporaryDirectory() as d:
            from task_proposer.artifacts import seal
            ref=seal(Path(d),dict(schema_version='calibration_batch_binding_v1',qualified=False))
            with self.assertRaisesRegex(ValueError,'private production run'):prod.ProductionReportProducer(ref,d)

    def test_scope_binding_does_not_accept_calibration_descriptor(self):
        import task_generator.lift_production as prod
        descriptor={'schema_version':'native_task_v2','calibration_only':True,'mode':'calibration'}
        with self.assertRaises(ValueError):prod.require_production_descriptor(descriptor)
        descriptor.update(calibration_only=False,mode='production')
        self.assertEqual(prod.require_production_descriptor(descriptor),descriptor)

    def test_adaptation_manifest_cannot_rehash_changed_algorithm(self):
        import task_generator.lift_worker as api
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as d:
            manifest=api.materialize_helpers(ROOT,Path(d)/'helpers')
            name='audit_lift_oracle.py';p=Path(manifest['helpers'][name]['path'])
            p.write_text(p.read_text().replace("object_cap=min(.003,.05*feature)","object_cap=1000."))
            manifest['helpers'][name]=file_ref(p)
            with self.assertRaises(ValueError):api.verify_helpers(manifest)

class ProductionHardeningTests(unittest.TestCase):
    def test_actual_descriptor_without_invented_mode_field_is_supported(self):
        from task_generator.lift_production import require_production_descriptor
        descriptor=dict(schema_version='native_task_v2',calibration_only=False)
        self.assertEqual(require_production_descriptor(descriptor),descriptor)

    def test_result_report_identity_and_registry_must_be_revalidated(self):
        from task_generator.lift_worker import validate_result_identity
        from task_proposer.artifacts import seal
        from task_generator.lift_verifier import unknown_report,evidence_id
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=dict(operation='seed',task_id='A',seed=5,config={'path':'/a','sha256':'a'*64},build_manifest={'path':'/b','sha256':'b'*64},policy={'path':'/c','sha256':'c'*64})
            raw=seal(root,{'actual':'partial native observation'})
            report=seal(root,unknown_report('FOREIGN','a'*64,'verify:F01_v1',5,'not tested'))
            result=dict(schema_version='private_lift_worker_result_v1',request=request,qualified=False,profile_enabled=False,measurement_refs=[raw],evidence_registry={evidence_id(raw):raw},execution={'mode':'private_production_verification_v1'},report=report)
            with self.assertRaises(ValueError):validate_result_identity(result,request)
            result['report']=seal(root,unknown_report('A','a'*64,'verify:F01_v1',5,'not tested'))
            self.assertIs(validate_result_identity(result,request),result)
            result['evidence_registry']={'forged-key':raw}
            with self.assertRaises(ValueError):validate_result_identity(result,request)

    def test_seed_receipts_differing_policy_physics_are_rejected_before_native(self):
        from task_generator.lift_worker import materialize_helpers
        from task_generator.lift_production import ProductionReportProducer
        from task_generator.lift_measurements import SPEC_CAPS
        from task_generator.lift_verifier import GLOBAL_CHECKS,SEED_CHECKS
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);helpers=materialize_helpers(ROOT,root/'helpers');href=seal(root,helpers)
            evaluation=seal(root,dict(profile_ref='verify:F01_v1',max_penetration_m=.001))
            profile=seal(root,dict(id='verify:F01_v1',enabled=True,physics={'different':True},evaluation_profile=evaluation,stability_caps=SPEC_CAPS,required_checks=dict(global_checks=list(GLOBAL_CHECKS),seed_checks=list(SEED_CHECKS))))
            calibration=seal(root,dict(status='pass',profile_sha256=profile['sha256'],profile_ref='verify:F01_v1'))
            caps=seal(root,dict(enabled=False,stage='calibration_caps_not_production_thresholds'))
            policy=seal(root,dict(profile=profile,calibration=calibration,evaluation=evaluation,caps=caps,helpers=href))
            run=seal(root,dict(schema_version='private_lift_production_run_v1',qualified=False,policy=policy))
            with self.assertRaisesRegex(ValueError,'numeric evaluation/stability'):ProductionReportProducer(run,root)

class PrivateSourceClosureTests(unittest.TestCase):
    def test_helper_source_refs_remain_inside_private_closure(self):
        from task_generator.lift_worker import materialize_helpers
        with tempfile.TemporaryDirectory() as d:
            folder=(Path(d)/'helpers').resolve();manifest=materialize_helpers(ROOT,folder)
            for ref in [*manifest['originals'].values(),*manifest['helpers'].values()]:self.assertTrue(Path(ref['path']).is_relative_to(folder))

    def test_original_registration_is_private_exact_three_source_copy(self):
        from task_generator.lift_worker import materialize_registration
        from task_generator.lift_global_controls import _original_tool
        with tempfile.TemporaryDirectory() as d:
            manifest=materialize_registration(ROOT,Path(d)/'registration')
            self.assertEqual(len(manifest['sources']),3)
            tool=_original_tool(manifest['tool'])
            from tools.register_libero_family import verify_reopen
            self.assertEqual(tool.verify_reopen.__code__.co_code,verify_reopen.__code__.co_code)
            self.assertTrue(all(Path(ref['path']).is_relative_to(Path(d).resolve()) for ref in manifest['sources'].values()))

class ProductionLifecycleTests(unittest.TestCase):
    def test_lost_lease_stops_active_child(self):
        import os
        from task_generator.lift_worker import run_serial
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);pid_path=path/'pid';calls=[]
            def beat():
                calls.append(1)
                if pid_path.exists():raise RuntimeError('lease lost')
            program='import os,time,pathlib; pathlib.Path('+repr(str(pid_path))+').write_text(str(os.getpid())); time.sleep(5)'
            with self.assertRaisesRegex(RuntimeError,'lease lost'):run_serial([sys.executable,'-c',program],cwd=d,env={},folder=path/'run',heartbeat=beat,poll_seconds=.01)
            self.assertTrue(pid_path.exists())
            with self.assertRaises(ProcessLookupError):os.kill(int(pid_path.read_text()),0)

    def test_generated_contract_enforces_production_gate_without_native(self):
        import importlib.util
        from task_generator.lift_worker import materialize_helpers
        config=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-config.json').read_bytes())
        with tempfile.TemporaryDirectory() as d:
            manifest=materialize_helpers(ROOT,Path(d)/'helpers');path=manifest['helpers']['audit_lift_oracle.py']['path']
            spec=importlib.util.spec_from_file_location('derived_contract_gate_test',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            self.assertEqual(module.production_subject(config,calibration_only=False),'object')
            with self.assertRaises(ValueError):module.production_subject(config,calibration_only=True)
            self.assertEqual(module.native_protocol(20)['initial_hold_duration_s'],1.)
            self.assertEqual(module.native_protocol(20)['grasp_hold_duration_s'],1.)
            self.assertEqual(module.native_protocol(20)['stability_tail_duration_s'],.2)

class ProductionModelScopeTests(unittest.TestCase):
    def test_enabled_scope_requires_exact_calibrated_actual_model(self):
        from task_generator.lift_production import validate_production_model
        bound='3'*64;profile=dict(native_model_fields_sha256=bound)
        self.assertEqual(validate_production_model(profile,bound),bound)
        for bad in ('4'*64,None,'not-a-hash'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):validate_production_model(profile,bad)
        with self.assertRaises(ValueError):validate_production_model({},bound)

    def test_disabled_policy_defers_without_any_native_launch(self):
        from task_generator.lift_worker import LiftWorkerCallbacks
        from task_generator.worker import AwaitingNative
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);profile=seal(root,dict(enabled=False));policy=seal(root,dict(profile=profile));callbacks=LiftWorkerCallbacks(None,root,policy)
            result=callbacks.prepare_verification({},lambda:None)
            self.assertIsInstance(result,AwaitingNative);self.assertEqual(result.status,'awaiting_calibration')

class ProductionImportProofTests(unittest.TestCase):
    def test_new_decoder_and_runner_imports_need_frozen_inventory(self):
        from task_generator.lift_worker import validate_production_sources,PRODUCTION_MODULES
        from task_proposer.artifacts import file_ref,seal
        with tempfile.TemporaryDirectory() as d:
            code=Path(d).resolve()/'code';code.mkdir();origins={};files={}
            for name in PRODUCTION_MODULES:
                relative=name.replace('.','/')+'.py';path=code/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('# offline source proof test\n');origins[name]=file_ref(path);files[relative]=origins[name]['sha256']
            manifest=seal(code,dict(files=files))
            self.assertTrue(validate_production_sources(origins,manifest))
            foreign=Path(d).resolve()/'foreign.py';foreign.write_text('# offline source proof test\n')
            altered=dict(origins);altered['task_generator.lift_production']=file_ref(foreign)
            with self.assertRaises(ValueError):validate_production_sources(altered,manifest)
            altered=dict(origins);altered.pop('task_generator.lift_worker')
            with self.assertRaises(ValueError):validate_production_sources(altered,manifest)

class ProductionUnknownProbeTests(unittest.TestCase):
    def test_finite_unknown_changes_probe_and_never_skips_task(self):
        from task_generator.lift_worker import LiftWorkerCallbacks
        from task_generator.worker import AwaitingNative
        from task_generator.lift_verifier import unknown_report
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);profile=seal(root,dict(enabled=True));campaign=seal(root,dict(unseen_seeds=[]));policy=seal(root,dict(profile=profile,preflight_seeds=list(range(1,16)),evaluation_campaign=campaign,excluded_eval_seeds=[]))
            calls=[]
            class OfflineUnknownClassification(LiftWorkerCallbacks):
                def _dispatch(self,job,operation,heartbeat,**values):
                    calls.append(values['probe_seed'])
                    return dict(report=seal(root,unknown_report('t','a'*64,'v',None,'finite candidate missed')))
            callbacks=OfflineUnknownClassification(None,root,policy);job=dict(task_id='t',build_manifest={'path':'/build','sha256':'b'*64})
            for _ in range(17):self.assertIsInstance(callbacks.prepare_verification(job,lambda:None),AwaitingNative)
            self.assertEqual(calls,list(range(1,18)))
            self.assertEqual(len(list((root/'production-preflight').rglob('probe-*.json'))),17)

class ProductionFinalRegistrationTests(unittest.TestCase):
    def test_final_registration_matches_measured_candidate_entry_not_only_itself(self):
        from task_generator.lift_production import verify_selected_entries
        from task_proposer.artifacts import seal
        from tools import register_libero_family as tool
        from tests.generator.test_lift_global_controls import ReopenReceiptContentTests
        _,_,initial,_=ReopenReceiptContentTests().fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);evidence=[];measured={}
            for row in initial:
                ref=seal(root,row);evidence.append(dict(seed=row['seed'],initial_state=ref,reopen_evidence=ref));measured[row['seed']]=dict(entry_snapshot=ref)
            self.assertEqual(len(verify_selected_entries(evidence,measured,tool=tool)),15)
            changed=copy.deepcopy(initial[0]);changed['poses']['cube']['position_m'][0]+=.001
            measured[changed['seed']]['entry_snapshot']=seal(root,changed)
            with self.assertRaises(ValueError):verify_selected_entries(evidence,measured,tool=tool)

class ProductionEvaluationSeedTests(unittest.TestCase):
    def test_evaluation_campaign_is_explicit_and_cannot_be_relabelled(self):
        from task_generator.lift_worker import evaluation_seeds
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            campaign=seal(Path(d),dict(unseen_seeds=[66,67]));policy=dict(evaluation_campaign=campaign,excluded_eval_seeds=[66,67])
            self.assertEqual(evaluation_seeds(policy),[66,67])
            with self.assertRaises(ValueError):evaluation_seeds(dict(policy,excluded_eval_seeds=[]))
            with self.assertRaises(ValueError):evaluation_seeds({})

    def test_preflight_and_unbounded_probes_avoid_evaluation_seeds(self):
        from task_generator.lift_worker import probe_seed
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            campaign=seal(Path(d),dict(unseen_seeds=[16,18]));policy=dict(evaluation_campaign=campaign,excluded_eval_seeds=[16,18],preflight_seeds=list(range(1,16)))
            self.assertEqual([probe_seed(policy,i) for i in range(18)],list(range(1,16))+[17,19,20])
            with self.assertRaises(ValueError):probe_seed(dict(policy,preflight_seeds=list(range(2,17))),0)

    def test_verify_seed_rejects_explicit_evaluation_seed_without_scene(self):
        from task_generator.lift_worker import LiftWorkerCallbacks
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);campaign=seal(root,dict(unseen_seeds=[1001]));policy=seal(root,dict(evaluation_campaign=campaign,excluded_eval_seeds=[1001]))
            class NeverNative(LiftWorkerCallbacks):
                def _dispatch(self,*args,**kwargs):raise AssertionError('evaluation seed reached native child')
            callbacks=NeverNative(None,root,policy)
            with self.assertRaises(ValueError):callbacks.verify_seed({},1001,lambda:None)
