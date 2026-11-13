"""Cross-campaign orchestration fixtures are not native calibration evidence."""
import copy,json,tempfile,unittest
from pathlib import Path
from task_proposer.artifacts import seal,read_ref

class CalibrationMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
    def test_checkpoint_snapshot_keeps_original_bytes_after_live_progress(self):
        from task_generator.calibration_merge import snapshot_calibration_checkpoint
        p=self.root/'jobs.json';raw=b'{"schema_version":"acceptance_checkpoint_v2", "jobs":{}, "results":{}, "fingerprints":{}}\n';p.write_bytes(raw)
        ref=snapshot_calibration_checkpoint(p,self.root,self.root/'snapshots');p.write_text('{}')
        snapshot=read_ref(ref);self.assertEqual(Path(snapshot['checkpoint']['path']).read_bytes(),raw)
        self.assertEqual(snapshot['source_path'],str(p));self.assertFalse(snapshot['campaign_complete_claimed'])
    def test_catalog_extension_rejects_overwritten_or_missing_old_record(self):
        from task_generator.calibration_merge import require_catalog_extension
        old={k:{'old':{'id':'old','value':1}} for k in ('assets','profiles','structures')}
        new=copy.deepcopy(old);new['profiles']['new']={'id':'new','value':2}
        require_catalog_extension(old,new)
        for group in old:
            bad=copy.deepcopy(new);bad[group]['old']['value']=2
            with self.subTest(group=group),self.assertRaisesRegex(ValueError,'record'):require_catalog_extension(old,bad)
        bad=copy.deepcopy(new);del bad['assets']['old']
        with self.assertRaisesRegex(ValueError,'record'):require_catalog_extension(old,bad)
    def test_selection_requires_exact_final_configuration_and_retains_whole_scope(self):
        from task_generator.calibration_merge import select_completed_scopes
        a=seal(self.root,{'config':'a'});b=seal(self.root,{'config':'b'});new=seal(self.root,{'config':'new'})
        checkpoint={'jobs':{},'results':{'g:calibration_scope':{'case_id':'g:calibration_scope','status':'pass','keys':['a','b'],'policies':{'a':{},'b':{}}},'g:calibration_assemble':{'case_id':'g:calibration_assemble','status':'pass','promotion_receipt_ref':{'path':'fixture','sha256':'x'}}}}
        source={'a':a,'b':b};selected={'a':'a','b':'b'}
        self.assertEqual(len(select_completed_scopes(checkpoint,source,source,selected)),1)
        with self.assertRaisesRegex(ValueError,'configuration'):select_completed_scopes(checkpoint,source,{'a':a,'b':new},selected)
        self.assertEqual(select_completed_scopes(checkpoint,source,source,{'a':'a'})[0][0]['keys'],['a','b'])
        del checkpoint['results']['g:calibration_assemble']
        self.assertEqual(select_completed_scopes(checkpoint,source,source,selected),[])

if __name__=='__main__':unittest.main()

class CrossCampaignIntegrationTests(unittest.TestCase):
    """Real metadata/policy flow; native attestation/promotion boundaries stubbed."""
    def setUp(self):
        import hashlib
        from task_proposer.contracts import FAMILIES
        from task_proposer.identity import canonical
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.out=self.root/'out'
        self.catalog=seal(self.root,{g:{'old':{'id':'old'}} for g in ('assets','profiles','structures')});extension=read_ref(self.catalog);extension['profiles']['new']={'id':'new'};self.extension=seal(self.root,extension)
        self.annotations=seal(self.root,{g:{'old':{'id':'old'}} for g in ('assets','profiles','structures')});self.protocol=seal(self.root,{'preflight_seed':1001});self.eval=seal(self.root,{'unseen_seeds':[77]});self.closure=seal(self.root,{'original':True})
        code=seal(self.root,{'code_sha256':'fixed'});identity=dict(python_sha256='python',code_manifest=code,sdk_lock=seal(self.root,{'sdk':1}),helper_script=seal(self.root,{'helper':1}),child_script=seal(self.root,{'child':1}))
        self.rows=[dict(case_id=f'{f}-{i}',family=f,config_ref=seal(self.root,{'definition':{'family':f},'case':f'{f}-{i}'})) for f in sorted(FAMILIES) for i in range(2)]
        changed=copy.deepcopy(self.rows);next(r for r in changed if r['case_id']=='F02-1')['config_ref']=seal(self.root,{'definition':{'family':'F02'},'case':'F02-1','layout':'new'})
        self.target=seal(self.root,{'cases':changed});self.campaigns=[];self.source_outputs={};self.checkpoints={}
        for campaign_id,rows,catalog,done in [('old',self.rows,self.catalog,set(FAMILIES)-{'F02'}),('new',[r for r in changed if r['family']=='F02'],self.extension,{'F02'})]:
            lock=seal(self.root,dict(identity,mode='calibration',gpu='0',catalog=catalog));bindings={r['case_id']:dict(resource='gpu0',compile_runtime_ref=lock,registration_closure=self.closure) for r in rows}
            runtime=seal(self.root,dict(artifact_root=str(self.root),cases=bindings,resources={'gpu0':{'gpu':'0','slots':1}},annotations_ref=self.annotations,evaluation_campaign=self.eval,selection_rng_seed=7,excluded_seeds=[77]))
            versions=dict(protocol=self.protocol,catalog=catalog,annotations=self.annotations,cases={r['case_id']:dict(config=r['config_ref'],runtime=lock,registration_closure=self.closure) for r in rows})
            jobs={};results={}
            for row in rows:
                key=row['case_id']+':calibration_compile';jobs[key]=dict(case_id=key,dependencies=[],input_versions=versions)
                build=seal(self.root,dict(config=row['config_ref'],runtime_lock=seal(self.root,{'proof_native_compile_runtime':lock})))
                results[key]=dict(case_id=key,status='pass',build_manifest=build)
            for family in sorted(set(r['family'] for r in rows)):
                members=[r for r in rows if r['family']==family];key=family+':calibration_scope';assemble=family+':calibration_assemble'
                profile=seal(self.root,{'id':family,'enabled':True});policies={}
                for row in members:
                    controls=seal(self.root,dict(profile=profile,config_hash=row['config_ref']['sha256']));policies[row['case_id']]=seal(self.root,dict(profile=profile,goal_controls=controls,preflight_seed=1001,registration_closure=self.closure))
                jobs[key]=dict(case_id=key,dependencies=[r['case_id']+':calibration_compile' for r in members],input_versions=versions)
                results[key]=dict(case_id=key,status='pass',keys=list(policies),policies=policies,profile=profile)
                jobs[assemble]=dict(case_id=assemble,dependencies=[key],input_versions=versions)
                if family in done:
                    record=seal(self.root,dict(status='pass',profile_ref=family,profile_sha256=profile['sha256'],good_cases=[{'seed':1002 if campaign_id=='old' else 2002}]))
                    receipt=seal(self.root,dict(source_catalog=catalog,source_annotations=self.annotations,profile=profile,calibration=record,catalog=catalog,annotations=self.annotations))
                    results[assemble]=dict(case_id=assemble,status='pass',promotion_receipt_ref=receipt,calibration_ref=record)
                    self.source_outputs[record['sha256']]=(catalog,self.annotations)
            # A failed unrelated old scope must not block other measured scopes;
            # its actual sampled seed must still be excluded from production.
            key='observed-failed';jobs[key]=dict(case_id=key,dependencies=[],input_versions=versions,seed=9001 if campaign_id=='old' else 9002)
            results[key]=dict(case_id=key,status='fail',reason='actual child failure',native_result=seal(self.root,dict(request={'schema_version':'native_verifier_request_v1','operation':'seed','seed':9101 if campaign_id=='old' else 9102},evidence_registry={})))
            fingerprints={}
            def fp(key):
                if key not in fingerprints:fingerprints[key]=hashlib.sha256(canonical(dict(job=jobs[key],dependencies={d:fp(d) for d in jobs[key]['dependencies']})).encode()).hexdigest()
                return fingerprints[key]
            for k in jobs:fp(k)
            checkpoint=dict(schema_version='acceptance_checkpoint_v2',jobs=jobs,results=results,fingerprints=fingerprints);self.checkpoints[campaign_id]=checkpoint
            path=self.root/(campaign_id+'-jobs.json');path.write_text(json.dumps(checkpoint))
            from task_generator.calibration_merge import snapshot_calibration_checkpoint
            snapshot=snapshot_calibration_checkpoint(path,self.root,self.root/'snapshots')
            self.campaigns.append(dict(id=campaign_id,matrix_ref=seal(self.root,{'cases':rows}),runtime_config_ref=runtime,checkpoint_snapshot_ref=snapshot))
        self.manifest=dict(schema_version='cross_campaign_calibration_inputs_v1',artifact_root=str(self.root),target_matrix_ref=self.target,catalog_ref=self.extension,annotations_ref=self.annotations,resources={'gpu0':{'gpu':'0','slots':1}},campaigns=self.campaigns,case_sources={r['case_id']:dict(campaign_id='new' if r['family']=='F02' else 'old',source_case_id=r['case_id']) for r in changed})
    def run_merge(self,manifest=None,promotion_error=False):
        from contextlib import ExitStack
        from unittest.mock import patch
        from task_generator.calibration_merge import merge_calibration_campaigns
        def promote(cat,ann,profile,calibration,runtime,root,out):
            if promotion_error:raise ValueError('actual calibration reassembly failed')
            return dict(catalog_ref=cat,annotations_ref=ann,promotion_receipt_ref=seal(self.root,{'verified_calibration':calibration}))
        with ExitStack() as stack:
            stack.enter_context(patch('task_generator.native_worker.verify_runtime',side_effect=lambda ref,root:read_ref(ref,root)))
            stack.enter_context(patch('task_generator.qualification.verify_build_tree',side_effect=lambda ref,root:read_ref(ref,root)))
            stack.enter_context(patch('task_generator.promotion.promote_calibrated_catalog',side_effect=promote))
            return read_ref(merge_calibration_campaigns(seal(self.root,manifest or self.manifest),self.out))
    def test_two_campaigns_keep_own_policies_and_failed_scope_seed_history(self):
        result=self.run_merge();self.assertEqual(result['ready_case_count'],26);self.assertEqual(result['status'],'calibration_ready');self.assertFalse(result['qualified'])
        old=read_ref(result['cases']['F01-0']['verification_policy_ref']);new=read_ref(result['cases']['F02-1']['verification_policy_ref'])
        self.assertNotEqual(old['profile'],new['profile']);self.assertIn(9001,new['excluded_seeds']);self.assertIn(9002,old['excluded_seeds'])
        # Both campaigns' actual calibration seeds must be isolated for every case.
        self.assertIn(2002,old['excluded_seeds']);self.assertIn(1002,new['excluded_seeds']);self.assertIn(9101,new['excluded_seeds']);self.assertIn(9102,old['excluded_seeds'])
    def test_reassembly_failure_cannot_publish_a_runtime(self):
        with self.assertRaisesRegex(ValueError,'reassembly'):self.run_merge(promotion_error=True)
        self.assertFalse((self.out/'runtime-config').exists())
    def test_wrong_configuration_or_sdk_or_protocol_is_rejected(self):
        bad=copy.deepcopy(self.manifest);bad['case_sources']['F02-1']['campaign_id']='old'
        with self.assertRaisesRegex(ValueError,'configuration'):self.run_merge(bad)
        bad=copy.deepcopy(self.manifest);runtime=read_ref(bad['campaigns'][1]['runtime_config_ref']);binding=runtime['cases']['F02-0'];lock=read_ref(binding['compile_runtime_ref']);lock['sdk_lock']=seal(self.root,{'sdk':2});binding['compile_runtime_ref']=seal(self.root,lock);bad['campaigns'][1]['runtime_config_ref']=seal(self.root,runtime)
        with self.assertRaises(ValueError):self.run_merge(bad)
