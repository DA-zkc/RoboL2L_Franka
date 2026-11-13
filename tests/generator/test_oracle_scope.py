"""Private local-claim contracts; no assertion of complete task solvability."""
import copy
from types import SimpleNamespace
import unittest


class LocalOracleClaimTests(unittest.TestCase):
 def context(self):
  return SimpleNamespace(config={'definition':{'task_id':'task'}},build={'config':{'sha256':'a'*64}},seed=1002)
 def spec(self):
  from task_generator.oracle_checks import CheckSpec
  return CheckSpec('oracle.place.local_path','local_path','place','verify')
 def claim(self):
  from task_generator.oracle_scope import make_local_claim
  return make_local_claim(self.context(),self.spec(),evidence_mode='kinematic_segment',reference_qpos=[0.,.1],state_origin='constructed_local_configuration',operation_interval=dict(kind='cartesian_corridor',source_basis={'kind':'source_functional_geometry','geom_ids':[1,2],'required_start_position_m':[0.,0.,0.],'required_end_position_m':[.2,0.,0.],'required_distance_m':.2,'axis_world':[1.,0.,0.],'reference_point':'robot_site','measured_samples_checked':41},start={'qpos':[0.,.1],'position_m':[0.,0.,0.]},end={'qpos':[.2,.1],'position_m':[.2,0.,0.]},complete_required_interval=True),samples_checked=41,parameters={'max_penetration_m':.003,'sweep_joint_step':.01,'position_tolerance_m':.002})
 def validate(self,claim):
  from task_generator.oracle_scope import validate_local_claim
  return validate_local_claim(claim,check_id=self.spec().check_id,condition_id='place',task_id='task',config_hash='a'*64,seed=1002,status='pass')
 def test_claim_binds_actual_seed_condition_state_interval_and_finite_thresholds(self):
  claim=self.claim();self.assertTrue(self.validate(claim));self.assertFalse(claim['full_solution_validated'])
  self.assertFalse(claim['reference_state']['dynamically_reached_from_reset']);self.assertEqual(claim['samples_checked'],41)
 def test_global_success_or_spliced_trajectory_claims_are_rejected(self):
  claim=self.claim()
  for changed in [dict(full_solution_validated=True),dict(scope='complete_policy'),dict(evidence_mode='complete_rollout')]:
   bad=dict(claim,**changed)
   with self.subTest(changed=changed),self.assertRaises(ValueError):self.validate(bad)
 def test_seed_condition_config_and_source_basis_cannot_be_laundered(self):
  for field,value in [('seed',1003),('condition_id','other'),('config_hash','b'*64)]:
   claim=self.claim();claim['reference_state'][field]=value
   with self.subTest(field=field),self.assertRaises(ValueError):self.validate(claim)
  claim=self.claim();claim['operation_interval']['source_basis']={}
  with self.assertRaises(ValueError):self.validate(claim)
 def test_pass_needs_complete_required_interval_and_real_sample_count(self):
  for mutate in ('incomplete','empty_samples','nonfinite','no_qpos','invented_field'):
   claim=self.claim()
   if mutate=='incomplete':claim['operation_interval']['complete_required_interval']=False
   elif mutate=='empty_samples':claim['samples_checked']=0
   elif mutate=='nonfinite':claim['parameters']['max_penetration_m']=float('nan')
   elif mutate=='no_qpos':claim['reference_state']['qpos']=[]
   else:claim['solvable']=True
   with self.subTest(mutate=mutate),self.assertRaises(ValueError):self.validate(claim)
 def test_asserted_complete_cannot_hide_missing_or_truncated_geometry_interval(self):
  for mutation in ('no_basis_extent','short_end','zero_extent','wrong_axis','missing_segment_samples'):
   claim=self.claim();basis=claim['operation_interval']['source_basis']
   if mutation=='no_basis_extent':basis.pop('required_end_position_m')
   elif mutation=='short_end':claim['operation_interval']['end']['position_m']=[.05,0.,0.]
   elif mutation=='zero_extent':basis['required_end_position_m']=[0.,0.,0.];basis['required_distance_m']=0.
   elif mutation=='wrong_axis':basis['axis_world']=[0.,1.,0.]
   else:basis.pop('measured_samples_checked')
   with self.subTest(mutation=mutation),self.assertRaises(ValueError):self.validate(claim)

 def test_geometry_evidence_cannot_replace_path_sweep_measurement(self):
  claim=self.claim();claim['evidence_mode']='source_geometry'
  with self.assertRaisesRegex(ValueError,'mode'):self.validate(claim)

if __name__=='__main__':unittest.main()

class LocalCoverageVersionTests(unittest.TestCase):
 def context(self):
  from tests.generator.test_unified_verifier import UnifiedVerifierTests
  context=UnifiedVerifierTests().context('F01');context.config['definition']['task_id']='task';context.profile={'oracle_protocol':'necessary_local_v2'}
  return context
 def coverage(self):
  from task_generator.oracle_registry import create_registry
  from task_generator.oracle_checks import aggregate_condition_checks
  from task_generator.oracle_scope import make_local_claim
  context=self.context();context.build={'config':{'sha256':'a'*64}};context.seed=1002;context.measurements={};plan=create_registry().plan(context)
  for spec in plan:
   mode='shared_configuration' if spec.kind=='shared_scene' else 'kinematic_segment' if spec.kind in ('local_path','object_sweep') else 'kinematic_configuration'
   claim=make_local_claim(context,spec,evidence_mode=mode,reference_qpos=[0.],state_origin='constructed_local_configuration',operation_interval={'kind':'configuration','source_basis':{'native_geom_ids':[1],'required_start_position_m':[0.,0.,0.],'required_end_position_m':[.1,0.,0.],'required_distance_m':.1,'axis_world':[1.,0.,0.],'reference_point':'payload','measured_samples_checked':3},'start':{'qpos':[0.],'position_m':[0.,0.,0.]},'end':{'qpos':[.1],'position_m':[.1,0.,0.]},'complete_required_interval':True},samples_checked=3,parameters={'max_penetration_m':.003,'position_tolerance_m':.002})
   context.measurements[spec.check_id]={'claim':claim,'samples_checked':3}
  checks=[dict(check_id=s.check_id,status='pass',required=True,profile_ref=s.profile_ref,measurements=[],evidence_refs=['actual'],reason='actual measured fixture') for s in plan]
  _,coverage=aggregate_condition_checks(context,plan,checks,config_hash='a'*64,seed=1002)
  return context,coverage
 def validate(self,context,coverage):
  from task_generator.qualification import validate_oracle_coverage
  return validate_oracle_coverage(coverage,context,config_hash='a'*64,seed=1002,evidence_ids={'actual'})
 def test_new_profile_requires_typed_local_claims_for_every_required_condition(self):
  context,coverage=self.coverage();self.assertEqual(coverage['schema_version'],'oracle_condition_coverage_v2');self.assertFalse(coverage['full_solution_validated']);self.assertTrue(self.validate(context,coverage))
  coverage['checks'][0].pop('claim')
  with self.assertRaises(ValueError):self.validate(context,coverage)
 def test_new_profile_rejects_old_coverage_and_scope_falsification(self):
  for field,value in [('schema_version','oracle_condition_coverage_v1'),('scope','complete_policy'),('full_solution_validated',True)]:
   context,coverage=self.coverage();coverage[field]=value
   with self.subTest(field=field),self.assertRaises(ValueError):self.validate(context,coverage)
 def test_legacy_profile_cannot_certify_new_semantics_by_reusing_profile_id(self):
  context,coverage=self.coverage();context.profile['oracle_protocol']='necessary_local_v1'
  with self.assertRaises(ValueError):self.validate(context,coverage)

class LocalProtocolVersionTests(unittest.TestCase):
 def test_new_profile_cannot_select_legacy_automatic_collector(self):
  from task_generator.oracle_scope import validate_profile_protocol
  for schema in ('automatic_native_v1',None):
   profile={'oracle_protocol':'necessary_local_v2','native_measurement_plan':{'schema_version':schema}}
   with self.subTest(schema=schema),self.assertRaises(ValueError):validate_profile_protocol(profile)
  self.assertTrue(validate_profile_protocol({'oracle_protocol':'necessary_local_v2','native_measurement_plan':{'schema_version':'automatic_native_v2'}}))
 def test_legacy_calibration_cannot_activate_new_profile_with_reused_id(self):
  from task_generator.oracle_scope import validate_calibration_protocol
  profile={'oracle_protocol':'necessary_local_v2'}
  with self.assertRaises(ValueError):validate_calibration_protocol(profile,{'status':'pass'})
  self.assertTrue(validate_calibration_protocol(profile,{'oracle_protocol':'necessary_local_v2','full_solution_validated':False}))
  with self.assertRaises(ValueError):validate_calibration_protocol(profile,{'oracle_protocol':'necessary_local_v2','full_solution_validated':True})

class NegativeLocalScopeTests(unittest.TestCase):
 def value(self):
  return dict(schema_version='native_injected_fault_v2',oracle_protocol='necessary_local_v2',full_solution_validated=False,profile_sha256='p'*64,config_hash='a'*64,seed=1002,build_manifest={'path':'/build','sha256':'b'*64},fault={'kind':'oracle_path_blocked'},measurement={'status':'unknown','reason':'candidate_sweep_collision','samples_checked':3,'baseline':{'status':'pass','samples_checked':3},'fault_injected':True,'positive_interval':{'qpos_start':[0.],'qpos_end':[.1]},'negative_interval':{'qpos_start':[0.],'qpos_end':[.1]},'collision_evidence':{'violating_contacts':[{'geom_pair':[1,2],'signed_distance_m':-.1}]}})
 def test_base_unknown_or_changed_interval_cannot_count_as_detected_negative(self):
  from task_generator.oracle_scope import validate_local_negative
  case=dict(seed=1002,config={'sha256':'a'*64},build_manifest={'path':'/build','sha256':'b'*64})
  for mutation in ('base_unknown','no_fault','different_interval'):
   value=self.value()
   if mutation=='base_unknown':value['measurement']['baseline']['status']='unknown'
   elif mutation=='no_fault':value['measurement']['fault_injected']=False
   else:value['measurement']['negative_interval']['qpos_end']=[.2]
   with self.subTest(mutation=mutation),self.assertRaises(ValueError):validate_local_negative(value,profile_sha256='p'*64,case=case)

 def test_old_fault_or_invented_collision_cannot_certify_new_local_checker(self):
  from task_generator.oracle_scope import validate_local_negative
  case=dict(seed=1002,config={'sha256':'a'*64},build_manifest={'path':'/build','sha256':'b'*64})
  self.assertTrue(validate_local_negative(self.value(),profile_sha256='p'*64,case=case))
  for mutation in ('old','wrongseed','emptycollision','emptysample','fullsolution'):
   value=self.value()
   if mutation=='old':value['schema_version']='native_injected_fault_v1'
   elif mutation=='wrongseed':value['seed']=1003
   elif mutation=='emptycollision':value['measurement']['collision_evidence']['violating_contacts']=[]
   elif mutation=='emptysample':value['measurement']['samples_checked']=0
   else:value['full_solution_validated']=True
   with self.subTest(mutation=mutation),self.assertRaises(ValueError):validate_local_negative(value,profile_sha256='p'*64,case=case)

class NegativeDriverCausalityTests(unittest.TestCase):
 def test_unknown_base_is_not_reported_as_a_detected_local_fault(self):
  import tempfile
  from pathlib import Path
  from unittest.mock import patch
  from task_proposer.artifacts import seal
  from task_generator.calibration_driver import CalibrationStageDriver
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);profile=seal(root,{'oracle_protocol':'necessary_local_v2'});policy=seal(root,{'profile':profile});config=seal(root,{})
   build=seal(root,{})
   injected=seal(root,dict(schema_version='native_injected_fault_v2',oracle_protocol='necessary_local_v2',full_solution_validated=False,profile_sha256=profile['sha256'],config_hash=config['sha256'],seed=1002,build_manifest=build,fault={'kind':'oracle_path_blocked'},measurement={'status':'unknown','samples_checked':0,'baseline':{'status':'unknown'},'fault_injected':False}))
   report=seal(root,{'status':'unknown','checks':[{'check_id':'oracle.local_path','status':'unknown','required':True,'evidence_refs':['fault']}]})
   native=seal(root,{'report':report,'evidence_registry':{'fault':injected}})
   class Collector:
    def __init__(self,*args):pass
    def collect_calibration(self,*args,**kwargs):return native
   driver=object.__new__(CalibrationStageDriver);driver.root=root;driver.cases={'a':{}};driver.store=None;driver.heartbeat=lambda:None
   driver.results={'g:calibration_scope':{'policies':{'a':policy}}};driver.job=lambda key:dict(config_ref=config,build_manifest=build)
   node=dict(stage='collect',group='g',task_case='a',collection_stage='seed',seed=1002,control=dict(check_id='oracle.local_path',expected_status='unknown',fault={'kind':'oracle_path_blocked'}))
   with patch('task_generator.calibration_driver.NativeVerifierCallbacks',Collector):result=driver._execute(node)
   self.assertEqual(result['status'],'pending');self.assertIn('baseline',result['reason']);self.assertEqual(result['native_result'],native)

class MeasurementClaimBindingTests(unittest.TestCase):
 def test_claim_sample_count_cannot_exceed_the_actual_measurement(self):
  from task_generator.oracle_scope import validate_measurement_claim
  fixture=LocalOracleClaimTests();claim=fixture.claim();spec=fixture.spec()
  kwargs=dict(check_id=spec.check_id,condition_id=spec.condition_id,task_id='task',config_hash='a'*64,seed=1002,status='pass')
  self.assertTrue(validate_measurement_claim({'claim':claim,'samples_checked':41},**kwargs))
  with self.assertRaises(ValueError):validate_measurement_claim({'claim':claim,'samples_checked':1},**kwargs)
  with self.assertRaises(ValueError):validate_measurement_claim({'claim':claim},**kwargs)
