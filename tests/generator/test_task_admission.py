"""Task admission uses exact task measurements, not development campaigns."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from task_proposer.artifacts import seal,read_ref
from tests.generator.test_config import fixture
from tests.generator.test_catalog_projection import synthetic_ready_control


class TaskAdmissionTests(unittest.TestCase):
    def test_physical_candidate_builds_without_development_calibration(self):
        from task_generator.config import resolve_bindings
        config,catalog=fixture('F01')
        catalog['production_scope_bindings']=[]
        for row in list(catalog['assets'].values())+list(catalog['profiles'].values()):
            row.pop('calibration_refs',None);row['calibration_status']='pending'
            if 'status' in row:row['status']='candidate_only'
        result=resolve_bindings(config,catalog)
        self.assertEqual(len(result['assets']),len(config['asset_bindings']))
        catalog['assets'][config['asset_bindings'][0]['manifest_id']]['source_hashes']={}
        with self.assertRaisesRegex(ValueError,'physical'):resolve_bindings(config,catalog)

    def test_projection_uses_source_domains_without_calibration_claim(self):
        from task_generator.catalog_projection import project_generator_inputs,record_sha256
        native,annotations,task=synthetic_ready_control()
        native['production_scope_bindings']=[]
        for rows in (native['assets'],native['profiles'],native['structures']):
            for row in rows.values():
                row.pop('calibration_refs',None);row['calibration_status']='pending';row['status']='candidate_only'
        for mid,row in annotations['assets'].items():row['native_sha256']=record_sha256(native['assets'][mid])
        for row in annotations['profiles'].values():row['native_sha256']=record_sha256(native['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
        for sid,row in annotations['structures'].items():row['native_sha256']=record_sha256(native['structures'][sid])
        result=project_generator_inputs(task,native,annotations)
        self.assertEqual(result['status'],'projected',result)
        self.assertFalse(result['calibration_required']);self.assertFalse(result['production_admissible']);self.assertTrue(result['task_verification_required'])
        annotations['profiles'][task['initialization']['profile_ref']]['parameter_domains'].pop()
        self.assertEqual(project_generator_inputs(task,native,annotations)['status'],'skip')

    def test_task_binding_rejects_missing_or_foreign_actual_prepared_evidence(self):
        from task_generator.business_runtime import bind_proposed_policy
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=seal(root,{'definition':{'task_id':'new'},'verification_profile':'verify'})
            build=seal(root,dict(task_id='new',config=config));profile=seal(root,dict(id='verify',enabled=True))
            prepared=dict(profile=profile,goal_controls=seal(root,dict(config_hash=config['sha256'],profile=profile)),source_derivation=seal(root,dict(build_manifest=build)),preflight_seed=1001)
            options=dict(registration_closure=seal(root,{}),evaluation_campaign=seal(root,{'unseen_seeds':[90]}),selection_rng_seed=7)
            with patch('task_generator.business_runtime._verify_prepared_origin'),patch('task_generator.business_runtime._build_runtime_identity',return_value={}):
                result=bind_proposed_policy(build,seal(root,prepared),[],root,**options)
                self.assertEqual(result['status'],'bound')
                policy=read_ref(result['policy_ref']);self.assertNotIn('calibration',policy);self.assertNotIn('global_report',policy)
                self.assertEqual(policy['excluded_seeds'],[1001]);self.assertEqual(policy['excluded_eval_seeds'],[90])
                contract=read_ref(policy['task_verification_contract']);self.assertEqual(contract['build_manifest'],build)
                broken=copy.deepcopy(prepared);broken['goal_controls']=seal(root,dict(config_hash='foreign',profile=profile))
                with self.assertRaisesRegex(ValueError,'control.*config'):bind_proposed_policy(build,seal(root,broken),[],root,**options)
                Path(prepared['source_derivation']['path']).write_text('{}')
                with self.assertRaisesRegex(ValueError,'hash'):bind_proposed_policy(build,seal(root,prepared),[],root,**options)

class TaskContractValidationTests(unittest.TestCase):
    def test_missing_unknown_contract_or_changed_input_is_rejected(self):
        from task_generator.task_verification import validate_task_contract
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=seal(root,dict(definition=dict(task_id='new'),verification_profile='verify'))
            build=seal(root,dict(task_id='new',config=config));profile=seal(root,dict(id='verify',enabled=True,oracle_protocol='necessary_local_v1'))
            controls=seal(root,dict(config_hash=config['sha256'],profile=profile))
            derivation=seal(root,dict(build_manifest=build));prepared=seal(root,dict(status='input_definitions_prepared',profile=profile,goal_controls=controls,source_derivation=derivation,preflight_seed=1001))
            contract=dict(schema_version='task_verification_contract_v1',task_id='new',build_manifest=build,config=config,profile=profile,goal_controls=controls,source_derivation=derivation,prepared_inputs=prepared,registration_closure=seal(root,{}),evaluation_campaign=seal(root,dict(unseen_seeds=[90])),selection_rng_seed=7,excluded_seeds=[1001],excluded_eval_seeds=[90],qualified=False,scope='per_task_environment_verification_not_development_calibration')
            with patch('task_generator.business_runtime._verify_prepared_origin'),patch('task_generator.business_runtime._build_runtime_identity',return_value={}):
                self.assertEqual(validate_task_contract(seal(root,contract),build,root)['profile'],profile)
                for mutation in ('schema','build','controls','missing'):
                    bad=copy.deepcopy(contract)
                    if mutation=='schema':bad['schema_version']='task_verification_contract_future'
                    if mutation=='build':bad['build_manifest']=seal(root,dict(task_id='foreign',config=config))
                    if mutation=='controls':bad['goal_controls']=seal(root,dict(config_hash='foreign',profile=profile))
                    if mutation=='missing':del bad['source_derivation']
                    with self.subTest(mutation=mutation),self.assertRaises((ValueError,KeyError)):
                        validate_task_contract(seal(root,bad),build,root)

class TaskQualificationEvidenceTests(unittest.TestCase):
    def qualification(self,root):
        from tests.generator.test_frozen_delivery import bundle
        from task_generator.oracle_registry import OracleContext,create_registry
        from task_generator.verifier import combine_checks
        from task_proposer.artifacts import file_ref
        _,data=bundle(root)
        q=read_ref(data['qualification']);build=read_ref(data['build_manifest']);config=read_ref(build['config'])
        descriptor=next(ref for ref in build['native_files'] if ref['path'].endswith('/native-task.json'))
        native=read_ref(descriptor);native['profiles']={c['profile_ref']:{} for c in config['definition']['goal']['conditions']}
        Path(descriptor['path']).write_text(__import__('json').dumps(native));new_descriptor=file_ref(descriptor['path'])
        build['native_files']=[new_descriptor if ref==descriptor else ref for ref in build['native_files']]
        # Registry preserves its exact descriptor hash even in an offline fixture.
        registry=read_ref(q['native_registry']);registry['suites'][0]['native_task_sha256']=new_descriptor['sha256']
        q['native_registry']=seal(root,registry);build_ref=seal(root,build);q['build_manifest']=build_ref
        profile=read_ref(q['profile']);profile['oracle_protocol']='necessary_local_v1'
        plan=create_registry().plan(OracleContext(config,native['profiles'],{}))
        profile['required_checks']['seed_checks']+=sorted({'oracle.'+spec.kind for spec in plan})
        q['profile']=seal(root,profile)
        tid=build['task_id']
        reports=[]
        for row in q['seed_reports']:
            seed=row['seed']
            coverage=seal(root,dict(schema_version='oracle_condition_coverage_v1',scope='necessary_geometry_and_local_witnesses_not_complete_policy',task_id=tid,config_hash=build['config']['sha256'],seed=seed,checks=[dict(check_id=spec.check_id,kind=spec.kind,condition_id=spec.condition_id,status='pass',evidence_refs=['fixture']) for spec in plan]))
            eid='coverage-'+str(seed);q['evidence_registry'][eid]=coverage
            checks=[dict(check_id=cid,status='pass',required=True,profile_ref=profile['id'],measurements=[],evidence_refs=[eid] if cid.startswith('oracle.') else ['fixture'],reason='offline evidence contract test') for cid in profile['required_checks']['seed_checks']]
            reports.append(dict(seed=seed,report=seal(root,combine_checks(tid,build['config']['sha256'],seed,profile['id'],profile['required_checks']['seed_checks'],checks))))
        q['seed_reports']=reports
        controls=seal(root,dict(config_hash=build['config']['sha256'],profile=q['profile']))
        derivation=seal(root,dict(build_manifest=build_ref));prepared=seal(root,dict(status='input_definitions_prepared',profile=q['profile'],goal_controls=controls,source_derivation=derivation,preflight_seed=2001))
        q['registration_closure']=seal(root,{'offline_fixture_only':True})
        contract=dict(schema_version='task_verification_contract_v1',qualified=False,scope='per_task_environment_verification_not_development_calibration',task_id=tid,build_manifest=build_ref,config=build['config'],profile=q['profile'],goal_controls=controls,source_derivation=derivation,prepared_inputs=prepared,registration_closure=q['registration_closure'],evaluation_campaign=seal(root,dict(unseen_seeds=[90])),selection_rng_seed=7,excluded_seeds=[2001],excluded_eval_seeds=[90])
        q['task_verification_contract']=seal(root,contract);del q['calibration']
        return q,build_ref

    def test_task_contract_without_calibration_still_rejects_unknown_missing_and_tampered_measurements(self):
        from task_generator.qualification import validate_qualification
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);q,build=self.qualification(root)
            # Only the external native producer is stubbed. All evidence graph,
            # check identity, Oracle condition coverage and hash checks are real.
            with patch('task_generator.business_runtime._verify_prepared_origin'),patch('task_generator.business_runtime._build_runtime_identity',return_value={}):
                checked=validate_qualification(seal(root,q),build,root)
                self.assertEqual(len(checked['reports']),20)
                excluded=copy.deepcopy(q);contract=read_ref(q['task_verification_contract']);contract['excluded_seeds']=sorted([q['seed_reports'][0]['seed'],2001]);excluded['task_verification_contract']=seal(root,contract)
                with self.assertRaisesRegex(ValueError,'excluded preparatory/evaluation'):validate_qualification(seal(root,excluded),build,root)
                for mutation in ('unknown','missing','unresolved'):
                    bad=copy.deepcopy(q);row=bad['seed_reports'][0];report=read_ref(row['report'])
                    if mutation=='unknown':report['checks'][0]['status']='unknown'
                    if mutation=='missing':report['checks'].pop()
                    if mutation=='unresolved':report['checks'][0]['evidence_refs']=['absent']
                    row['report']=seal(root,report)
                    with self.subTest(mutation=mutation),self.assertRaisesRegex(ValueError,'required task evidence|unresolved|contradicts evidence'):
                        validate_qualification(seal(root,bad),build,root)
                Path(q['seed_reports'][0]['report']['path']).write_text('{}')
                with self.assertRaisesRegex(ValueError,'hash'):validate_qualification(seal(root,q),build,root)

class TaskSamplingContractTests(unittest.TestCase):
    def test_frozen_sampler_cannot_drop_original_evaluation_or_preflight_exclusions(self):
        from task_generator.task_verification import validate_task_sampling
        contract=dict(selection_rng_seed=7,excluded_seeds=[1001],excluded_eval_seeds=[90,91])
        self.assertTrue(validate_task_sampling(contract,dict(selection_rng_seed=7,excluded=[90,91,1001])))
        for settings in (dict(selection_rng_seed=8,excluded=[90,91,1001]),dict(selection_rng_seed=7,excluded=[1001])):
            with self.subTest(settings=settings),self.assertRaises(ValueError):validate_task_sampling(contract,settings)
