import tempfile
import unittest
from pathlib import Path
from task_proposer.artifacts import seal,read_ref

class NativeVerifierCallbackTests(unittest.TestCase):
    def test_disabled_profile_waits_for_calibration_without_resampling(self):
        from task_generator.native_verifier import NativeVerifierCallbacks
        from task_generator.worker import AwaitingNative
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);profile=seal(root,{'id':'verify','enabled':False})
            policy=seal(root,{'profile':profile})
            callback=NativeVerifierCallbacks(None,root,policy)
            result=callback.prepare_verification({'config':{'verification_profile':'verify'}},lambda:None)
            self.assertIsInstance(result,AwaitingNative);self.assertEqual(result.status,'awaiting_calibration')

    def test_missing_measurement_plan_is_global_implementation_gap(self):
        from task_generator.native_verifier import validate_measurement_plan
        from task_generator.oracle_checks import CheckSpec,MissingChecker
        with self.assertRaisesRegex(MissingChecker,'measurement plan'):
            validate_measurement_plan([CheckSpec('oracle.g.grasp','grasp','g','p')],{})

    def test_no_full_rollout_phase_required_in_measurement_plan(self):
        from task_generator.native_verifier import validate_measurement_plan
        from task_generator.oracle_checks import CheckSpec
        plan=[CheckSpec('oracle.g.grasp','grasp','g','p'),CheckSpec('oracle.g.key_poses','key_poses','g','p')]
        data={'g':{'geometry_ref':{'path':'/geometry.json','sha256':'a'*64},'poses':[{'frame':'a','position_m':[0,0,.1]}]}}
        self.assertTrue(validate_measurement_plan(plan,data))

    def test_child_entrypoint_is_public_module_not_test_script(self):
        from task_generator.native_verifier_child import collect_seed, register_selected
        self.assertTrue(callable(collect_seed));self.assertTrue(callable(register_selected))

    def test_registration_loader_rejects_unlocked_script(self):
        from task_generator.native_verifier_child import load_registration_tool
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);script=root/'tool.py';script.write_text('raise RuntimeError("must not execute")')
            from task_proposer.artifacts import file_ref
            with self.assertRaisesRegex(ValueError,'locked'):
                load_registration_tool({'registration_tool':file_ref(script)}, {'runtime_root':tmp,'isolation_manifest':seal(root,{'source_hashes':{}})})

    def test_global_controls_require_every_goal_positive_and_three_negatives(self):
        from task_generator.native_verifier_child import validate_goal_control_plan
        config={'definition':{'goal':{'conditions':[{'id':'a'},{'id':'b'}]}}}
        rows=[{'condition_id':cid,'expected':expected,'frames':[{'joint_values':{}}],'source_refs':['source']} for cid in ('a','b') for expected in (True,False,False,False)]
        self.assertTrue(validate_goal_control_plan(config,{'cases':rows}))
        with self.assertRaises(ValueError):validate_goal_control_plan(config,{'cases':rows[:-1]})

    def test_runtime_origin_cannot_escape_frozen_core_inventory(self):
        from task_generator.native_verifier import validate_execution_origins
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);code=root/'code';code.mkdir();module=code/'module.py';module.write_text('# core')
            manifest=code/'runtime-code-manifest.json'
            from task_proposer.identity import canonical
            manifest.write_text(canonical({'files':{'module.py':file_ref(module)['sha256']}}))
            sdk=seal(root,{'module_roots':{},'files':{}});lock={'code_manifest':file_ref(manifest),'sdk_lock':sdk}
            self.assertTrue(validate_execution_origins({'task_generator':file_ref(module)},lock,required={'task_generator'}))
            outside=root/'module.py';outside.write_text('# core')
            with self.assertRaises(ValueError):validate_execution_origins({'task_generator':file_ref(outside)},lock,required={'task_generator'})

    def test_captured_registration_uses_exact_initial_then_reopen_rows(self):
        from task_generator.native_verifier_child import CapturedRegistrationRuntime
        runtime=CapturedRegistrationRuntime({'source':'locked'},{(1,'initial'):{'seed':1,'role':'initial'},(1,'reopen'):{'seed':1,'role':'reopen'}},'suite:0')
        self.assertEqual(runtime.collect('suite:0',1)['role'],'initial')
        self.assertEqual(runtime.collect('suite:0',1)['role'],'reopen')
        with self.assertRaises(ValueError):runtime.collect('suite:0',1)
        with self.assertRaises(ValueError):runtime.collect('other:0',1)

    def test_calibration_interface_does_not_require_production_activation(self):
        from task_generator.native_verifier import NativeVerifierCallbacks
        callback=NativeVerifierCallbacks(None,'/tmp',{'path':'/tmp/policy','sha256':'a'*64})
        calls=[]
        callback._dispatch=lambda job,stage,heartbeat,**values: calls.append((stage,values)) or {'result_ref':{'path':'/tmp/measurement','sha256':'b'*64}}
        result=callback.collect_calibration({'task_id':'task'},stage='seed',seed=1001,heartbeat=lambda:None)
        self.assertEqual(calls,[('seed',{'collection_mode':'calibration','seed':1001})])
        self.assertEqual(result['sha256'],'b'*64)
        with self.assertRaises(ValueError):callback.collect_calibration({},stage='register',heartbeat=lambda:None)

    def test_fault_injection_is_rejected_outside_calibration(self):
        from task_generator.native_verifier_child import validate_fault_request
        with self.assertRaises(ValueError):validate_fault_request({'collection_mode':'production','fault':{'kind':'negative_mass'}})
        with self.assertRaises(ValueError):validate_fault_request({'collection_mode':'calibration','fault':{'kind':'arbitrary_python'}})
        self.assertEqual(validate_fault_request({'collection_mode':'calibration','fault':{'kind':'negative_mass'}})['kind'],'negative_mass')

    def test_original_registration_closure_preserves_source_bytes(self):
        from task_generator.native_registration import materialize_registration,load_registration
        from task_proposer.artifacts import read_ref
        root=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            ref=materialize_registration(root,Path(tmp)/'original')
            closure=read_ref(ref);tool=load_registration(ref)
            self.assertEqual(Path(tool.__file__).read_bytes(),(root/'tools/register_libero_family.py').read_bytes())
            self.assertEqual(len(closure['sources']),4)
            self.assertEqual(tool.parse_seeds('1-15'),list(range(1,16)))

    def test_prepare_inputs_uses_same_calibration_child_without_activation_gate(self):
        from task_generator.native_verifier import NativeVerifierCallbacks
        class Callback(NativeVerifierCallbacks):
            def _dispatch(self,job,operation,heartbeat,**values):
                self.called=(operation,values);return {'result_ref':{'path':'/prepared.json','sha256':'b'*64}}
        callback=Callback(None,'/tmp',{'path':'/policy.json','sha256':'a'*64})
        protocol={'path':'/protocol.json','sha256':'c'*64}
        result=callback.prepare_inputs({'task_id':'t'},protocol,lambda:None)
        self.assertEqual(result['path'],'/prepared.json');self.assertEqual(callback.called,('prepare_inputs',{'collection_mode':'calibration','protocol':protocol}))

    def test_production_input_preparation_preserves_production_build_mode(self):
        from task_generator.native_verifier import NativeVerifierCallbacks
        class Callback(NativeVerifierCallbacks):
            def _dispatch(self,job,operation,heartbeat,**values):
                self.called=(operation,values);return {'result_ref':{'path':'/prepared.json','sha256':'b'*64}}
        callback=Callback(None,'/tmp',{'path':'/policy.json','sha256':'a'*64})
        protocol={'path':'/protocol.json','sha256':'c'*64}
        result=callback.prepare_production_inputs({'task_id':'t'},protocol,lambda:None)
        self.assertEqual(result['path'],'/prepared.json')
        self.assertEqual(callback.called,('prepare_inputs',{'collection_mode':'production','protocol':protocol}))

    def test_automatic_plan_audits_missing_implementation_instead_of_unknown_support(self):
        from task_generator.native_verifier import validate_measurement_plan
        from task_generator.oracle_checks import CheckSpec,MissingChecker
        declaration={'schema_version':'automatic_native_v1','generator':'source_functional_v1','search':{'gripper_closure_samples':8}}
        self.assertTrue(validate_measurement_plan([CheckSpec('oracle.g.grasp','grasp','g','p')],declaration))
        with self.assertRaisesRegex(MissingChecker,'unimplemented_kind'):
            validate_measurement_plan([CheckSpec('oracle.g.unimplemented','unimplemented_kind','g','p')],declaration)
        with self.assertRaisesRegex(ValueError,'bounded push probe'):
            validate_measurement_plan([CheckSpec('oracle.g.push_process','push_process','g','p')],declaration)
        declaration['search']['push_probe']={'duration_s':.2,'translation_per_control_m':.005}
        self.assertTrue(validate_measurement_plan([CheckSpec('oracle.g.push_process','push_process','g','p')],declaration))

    def test_contact_target_plan_requires_bounded_settling_definition(self):
        from task_generator.native_verifier import validate_measurement_plan
        from task_generator.oracle_checks import CheckSpec
        declaration={'schema_version':'automatic_native_v1','generator':'source_functional_v1','search':{'gripper_closure_samples':8}}
        for kind in ('support','cavity','fit','hang'):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError,'target stability'):
                validate_measurement_plan([CheckSpec('oracle.g.'+kind,kind,'g','p')],declaration)

    def test_seed_control_input_kinds_are_calibration_only(self):
        from task_generator.native_verifier_child import validate_fault_request
        from task_generator.native_negative import SEED_FAULT_KINDS
        for kind in SEED_FAULT_KINDS:
            with self.subTest(kind=kind):
                self.assertEqual(validate_fault_request({'collection_mode':'calibration','fault':{'kind':kind}})['kind'],kind)
                with self.assertRaises(ValueError):
                    validate_fault_request({'collection_mode':'production','fault':{'kind':kind}})

class DynamicNativeVerifierTests(unittest.TestCase):
    def test_every_collector_uses_actual_device_and_reuses_cache_without_rewriting_provenance(self):
        import json
        from unittest.mock import patch
        from task_generator.native_verifier import NativeVerifierCallbacks
        from task_generator.native_device import execution_device_scope
        from task_proposer.artifacts import file_ref,read_ref
        with tempfile.TemporaryDirectory() as tmp,tempfile.TemporaryDirectory() as external:
            root=Path(tmp);code=root/'code/task_generator';code.mkdir(parents=True)
            script=code/'native_verifier_child.py';script.write_text('# fixture child')
            manifest=seal(code.parent,dict(files={'task_generator/native_verifier_child.py':file_ref(script)['sha256']}))
            python=Path(external)/'python';python.write_text('# fixture interpreter')
            lock=dict(mode='calibration',runtime_root=tmp,python=str(python),code_manifest=manifest,gpu='7',egl_device_id='7')
            proof=seal(root,lock);registry=root/'registry-native.json';registry.write_text('{}')
            build=seal(root,dict(runtime_lock=seal(root,dict(proof_native_compile_runtime=proof)),config=seal(root,{}),native_files=[file_ref(registry)]))
            callback=NativeVerifierCallbacks(None,root,seal(root,{}));job=dict(task_id='task',build_manifest=build);calls=[]
            def run(command,**kwargs):
                request=json.loads(Path(command[command.index('--request')+1]).read_text());request.pop('parent_pid')
                calls.append((request,kwargs['env']))
                output=Path(command[command.index('--output')+1])
                if request['operation']=='assemble_registration':
                    self.assertIn('--child-script',command)
                    self.assertEqual(command[command.index('--child-script')+1],str(script))
                    preflight=dict(schema_version='native_verifier_launch_preflight_v1',launcher=file_ref(command[2]),child_script=file_ref(script),
                        request=file_ref(command[command.index('--request')+1]),runtime_lock=proof,python=file_ref(python),origins={},argv=command[2:])
                    Path(command[command.index('--preflight-output')+1]).write_text(json.dumps(preflight))
                execution=dict(script=file_ref(script),python=file_ref(python),runtime_lock=proof,origins={})
                if 'execution_device' in request:execution['execution_device']=request['execution_device']
                output.write_text(json.dumps(dict(request=request,execution=execution,offline_stub=True)))
                return dict(returncode=0)
            with patch('task_generator.native_worker.verify_runtime',return_value=lock),patch('task_generator.qualification.verify_build_tree'),patch('task_generator.native_process.run_serial',side_effect=run),patch('task_generator.native_verifier.validate_execution_origins',return_value=True):
                for operation in ('prepare_inputs','global','seed','capture','assemble_registration','register'):
                    with execution_device_scope(dict(resource='gpu0',gpu='0',egl_device_id='2')):
                        first=callback._dispatch(job,operation,lambda:None,collection_mode='calibration')
                    with execution_device_scope(dict(resource='gpu4',gpu='4')):
                        again=callback._dispatch(job,operation,lambda:None,cache_only=True,collection_mode='calibration')
                    self.assertEqual(first['result_ref'],again['result_ref'])
                    self.assertEqual(again['request']['execution_device']['gpu'],'0')
                    if operation=='assemble_registration':
                        from task_generator.qualification import verify_tree
                        receipt=read_ref(again['parent_launch'],root);verify_tree(again['parent_launch'],root,allowed_external_refs=[file_ref(python)])
                        self.assertEqual(receipt['child_script'],file_ref(script));self.assertEqual(receipt['runtime_lock'],proof)
                        self.assertEqual(receipt['launcher']['sha256'],file_ref(Path(__file__).resolve().parents[2]/'task_generator/native_verifier_launch.py')['sha256'])
                        self.assertNotIn('launcher',again['execution'])
                        from task_generator.native_verifier import validate_parent_launch
                        altered=dict(receipt,command=receipt['command']+['--unrecorded'])
                        value={k:v for k,v in again.items() if k!='result_ref'}
                        value['parent_launch']=seal(root/'invalid-receipts',altered)
                        with self.assertRaisesRegex(ValueError,'command changed'):
                            validate_parent_launch(value,root,file_ref(script),proof,lock)
            self.assertEqual(len(calls),6)
            for request,env in calls:
                self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'0');self.assertEqual(env['MUJOCO_EGL_DEVICE_ID'],'2')
                self.assertEqual(request['runtime_lock'],proof)
                self.assertNotIn('cache_only',request)

    def test_missing_cache_never_starts_a_native_process(self):
        from unittest.mock import patch
        from task_generator.native_verifier import NativeVerifierCallbacks,NativeCacheMiss
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);code=root/'code/task_generator';code.mkdir(parents=True)
            script=code/'native_verifier_child.py';script.write_text('# fixture child')
            manifest=seal(code.parent,dict(files={'task_generator/native_verifier_child.py':file_ref(script)['sha256']}))
            lock=dict(mode='production',runtime_root=tmp,code_manifest=manifest,gpu='0')
            proof=seal(root,lock)
            build=seal(root,dict(runtime_lock=seal(root,dict(proof_native_compile_runtime=proof)),config=seal(root,{})))
            callback=NativeVerifierCallbacks(None,root,seal(root,{}))
            with patch('task_generator.native_worker.verify_runtime',return_value=lock),patch('task_generator.qualification.verify_build_tree'),patch('task_generator.native_process.run_serial') as run:
                with self.assertRaises(NativeCacheMiss) as caught:
                    callback._dispatch(dict(task_id='task',build_manifest=build),'seed',lambda:None,cache_only=True,seed=1002)
                self.assertEqual(caught.exception.operation,'seed');self.assertEqual(caught.exception.seed,1002)
                run.assert_not_called()
                self.assertFalse(list(root.rglob('attempt-*')))

    def test_initial_state_reader_always_requires_the_existing_seed_receipt(self):
        from unittest.mock import patch
        from task_generator.native_verifier import NativeVerifierCallbacks
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);callback=NativeVerifierCallbacks(None,root,seal(root,{}))
            config=seal(root,{'unchanged':'configuration'});snapshot=seal(root,{'actual':'initial state'})
            report=seal(root,dict(seed=1002,task_id='task',config_hash=config['sha256']))
            job=dict(task_id='task',config_ref=config,config=read_ref(config),build_manifest=seal(root,dict(config=config)));heartbeat=lambda:None
            with patch.object(callback,'_dispatch',return_value=dict(report=report,entry_snapshot=snapshot)) as dispatch:
                self.assertEqual(callback.seed_initial_state(job,1002,heartbeat),snapshot)
                dispatch.assert_called_once_with(job,'seed',heartbeat,cache_only=True,seed=1002)

    def test_registration_runtime_uses_allocated_gpu_and_preserves_explicit_egl_device(self):
        import os
        from unittest.mock import patch
        from types import SimpleNamespace
        from task_generator.native_verifier_child import registration_runtime
        calls=[]
        def constructor(root,gpu,**kwargs):
            calls.append(gpu);os.environ['MUJOCO_EGL_DEVICE_ID']=str(gpu)
            return SimpleNamespace(options={'horizon':10,'camera_width':8,'camera_height':6},adapter_class=lambda **kwargs:None)
        options={'horizon':10,'camera_width':8,'camera_height':6}
        with patch.dict(os.environ,{}):
            runtime=registration_runtime(dict(execution_device=dict(gpu='4',egl_device_id='1')),dict(runtime_root='/runtime',gpu='7',egl_device_id='7'),SimpleNamespace(LiberoRuntime=constructor),options)
            self.assertEqual(runtime.options,options);self.assertEqual(calls,[4])
            self.assertEqual(os.environ['MUJOCO_EGL_DEVICE_ID'],'1')

    def test_registration_collect_and_provenance_use_supported_profile_options(self):
        import importlib.util
        from types import SimpleNamespace
        from unittest.mock import patch
        from task_generator.native_verifier_child import registration_runtime
        path=Path(__file__).resolve().parents[2]/'tools/register_libero_family.py'
        spec=importlib.util.spec_from_file_location('original_registration_option_fixture',path)
        tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)
        calls=[]
        class Adapter:
            def __init__(self,init_mode,horizon,camera_width,camera_height,post_settle_steps=10,control_frequency=20.):
                calls.append(dict(init_mode=init_mode,horizon=horizon,camera_width=camera_width,camera_height=camera_height,post_settle_steps=post_settle_steps,control_frequency=control_frequency))
            def close(self):calls.append('close')
        original=object.__new__(tool.LiberoRuntime);original.adapter_class=Adapter;original.source_roots={};original.options={'post_settle_steps':10}
        options=dict(init_mode='seeded',horizon=1000,camera_width=128,camera_height=128,post_settle_steps=20,control_frequency=20.)
        constructor=SimpleNamespace(LiberoRuntime=lambda *args,**kwargs:original)
        with patch.dict('os.environ',{}),patch.object(tool,'capture_snapshot',return_value={'actual':'snapshot'}):
            runtime=registration_runtime({},dict(runtime_root='/unused',gpu='1'),constructor,options)
            self.assertEqual(runtime.collect('suite:0',1002),{'actual':'snapshot'})
            self.assertEqual(calls,[options,'close'])
            self.assertEqual(runtime.provenance()['runtime_options'],options)
            options['post_settle_steps']=999
            self.assertEqual(runtime.options['post_settle_steps'],20)
            with self.assertRaises(TypeError):registration_runtime({},dict(runtime_root='/unused',gpu='1'),constructor,dict(runtime.options,unsupported_option=True))
