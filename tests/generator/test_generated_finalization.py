import copy
import unittest

class FinalizationBlocksTests(unittest.TestCase):
    def checkpoint(self):
        nodes={};results={}
        for stage in ('compile','prepare','seed:1002','seed:1003'):
            key='arbitrary:'+stage
            nodes[key]=dict(case_id=key,task_case='arbitrary',stage=stage.split(':')[0],seed=int(stage.split(':')[1]) if ':' in stage else None)
            results[key]=dict(status='pass',case_id=key,task_case='arbitrary')
        results['arbitrary:prepare'].update(seeds=[1002,1003],driver_setup={})
        return dict(jobs=nodes,results=results)

    def test_completed_block_restores_in_dependency_order_without_replacing_config(self):
        from task_generator.generated_finalization import completed_blocks
        cp=self.checkpoint();before=copy.deepcopy(cp)
        ready,blocked=completed_blocks([dict(case_id='arbitrary')],cp)
        self.assertEqual(ready['arbitrary'],['arbitrary:compile','arbitrary:prepare','arbitrary:seed:1002','arbitrary:seed:1003'])
        self.assertEqual(blocked,[]);self.assertEqual(cp,before)

    def test_pending_global_and_incomplete_blocks_are_never_qualified(self):
        from task_generator.generated_finalization import completed_blocks
        for modify in ('global','seed'):
            cp=self.checkpoint()
            if modify=='global':cp['results']['arbitrary:prepare']['status']='pending'
            else:del cp['results']['arbitrary:seed:1003']
            ready,blocked=completed_blocks([dict(case_id='arbitrary')],cp)
            self.assertEqual(ready,{})
            self.assertEqual(blocked[0]['case_id'],'arbitrary')
            self.assertFalse(blocked[0]['qualified'])

    def test_foreign_task_result_rejected_before_recovery(self):
        from task_generator.generated_finalization import completed_blocks
        cp=self.checkpoint();cp['results']['arbitrary:seed:1003']['task_case']='foreign'
        with self.assertRaisesRegex(ValueError,'identity'):
            completed_blocks([dict(case_id='arbitrary')],cp)

    def test_only_actual_frozen_outputs_are_eligible_for_handoff(self):
        from task_generator.generated_finalization import frozen_outputs
        report=dict(schema_version='generated_finalization_report_v1',cases=[
            dict(case_id='a',qualified=False,frozen_index=None),
            dict(case_id='b',qualified=True,frozen_index={'path':'frozen.json','sha256':'a'*64})])
        self.assertEqual([c['case_id'] for c in frozen_outputs(report)],['b'])
        report['cases'][1]['frozen_index']=None
        with self.assertRaisesRegex(ValueError,'frozen'):frozen_outputs(report)

    def test_cache_miss_defers_only_affected_case_and_keeps_other_cases(self):
        from task_generator.generated_finalization import restore_completed_blocks
        from task_generator.native_verifier import NativeCacheMiss
        calls=[]
        class Driver:
            def validate_cached(self,node,result):
                calls.append(node['case_id'])
                if node['case_id']=='missing':raise NativeCacheMiss('seed',1002,'/missing/result.json')
                return True
        cp=dict(jobs={key:dict(case_id=key) for key in ('first','missing','unreachable','other')},results={key:{} for key in ('first','missing','unreachable','other')})
        ready,blocked=restore_completed_blocks(Driver(),cp,{'a':['first','missing','unreachable'],'b':['other']},max_workers=2)
        self.assertEqual(ready,{'b':['other']});self.assertNotIn('unreachable',calls)
        self.assertEqual(blocked[0]['status'],'awaiting_evidence');self.assertFalse(blocked[0]['qualified'])
        self.assertEqual(blocked[0]['reason'],'native_cache_missing');self.assertEqual(blocked[0]['seed'],1002)

    def test_recovery_does_not_downgrade_evidence_identity_failure_to_pending(self):
        from task_generator.generated_finalization import restore_completed_blocks
        class Driver:
            def validate_cached(self,node,result):raise ValueError('immutable evidence changed')
        with self.assertRaisesRegex(ValueError,'immutable evidence'):
            restore_completed_blocks(Driver(),dict(jobs={'x':{}},results={'x':{}}),{'a':['x']},max_workers=1)

class FreshGeneratedQualificationTests(unittest.TestCase):
    def test_fresh_config_uses_common_graph_through_capture_and_freeze(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from tests.outer.test_worker import GeneratorWorkerTests
        from task_proposer.artifacts import seal,read_ref
        from task_generator.generated_finalization import finalize_generated
        fixture=GeneratorWorkerTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        callbacks=fixture.service().callbacks;captures=[]
        def capture(job,seed,role,heartbeat):
            captures.append((seed,role));return dict(seed=seed,role=role)
        def assemble(job,seeds,refs,heartbeat):
            self.assertEqual(len(refs),30);return {'result_ref':{'fixture':True}}
        verifier=SimpleNamespace(compile=callbacks.compile,prepare_verification=callbacks.prepare_verification,
            verify_seed=callbacks.verify_seed,capture_entry=capture,assemble_registration=assemble,
            freeze=lambda job,seeds,hb,**kw:callbacks.freeze(job,seeds,hb))
        ref=seal(fixture.root,dict(fixture=True))
        spec=seal(fixture.root,dict(artifact_root=str(fixture.root),cases=[dict(case_id='arbitrary-generated-id',config_ref=fixture.build['config'])],
            protocol_ref=ref,compile_runtime_ref=ref,task_verification={},resources={'default':{'slots':4}},native_parallel={'max_scenes':4}))
        with patch('task_generator.business_runtime.BusinessNativeCallbacks',return_value=verifier), \
             patch('task_proposer.store.OuterStore',return_value=fixture.store), \
             patch('task_generator.scene_budget.runtime_scene_budget',return_value=None), \
             patch('task_generator.native_device.runtime_execution_devices',return_value=None), \
             patch('task_generator.native_device.runtime_resource_admission',return_value=None):
            result=read_ref(finalize_generated(spec,None,output=fixture.root/'fresh'))
        self.assertTrue(result['cases'][0]['qualified'],result)
        self.assertEqual(len(captures),30)
        self.assertEqual(len({s for s,r in captures}),15)
        self.assertFalse(result['training_started'])
        self.assertEqual(read_ref(fixture.build['config']),fixture.config)
