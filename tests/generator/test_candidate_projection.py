import copy,unittest
from tests.generator.test_catalog_projection import synthetic_ready_control
from task_generator.catalog_projection import project_generator_inputs,record_sha256

class CandidateProjectionTests(unittest.TestCase):
    def pending(self):
        n,a,t=synthetic_ready_control()
        for rows in (n['assets'],n['profiles'],n['structures']):
            for row in rows.values():row.update(status='candidate_only',enabled=False,calibration_status='pending',calibration_refs=[])
        for key,row in a['assets'].items():row['native_sha256']=record_sha256(n['assets'][key])
        for row in a['profiles'].values():row['native_sha256']=record_sha256(n['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
        for key,row in a['structures'].items():row['native_sha256']=record_sha256(n['structures'][key])
        return n,a,t
    def test_candidate_readiness_only_is_bypassed_without_promoting_sources(self):
        n,a,t=self.pending();before=copy.deepcopy((n,a,t));n['production_scope_bindings']=[];before=copy.deepcopy((n,a,t))
        self.assertEqual(project_generator_inputs(t,n,a)['status'],'projected')
        result=project_generator_inputs(t,n,a,mode='calibration')
        self.assertEqual(result['status'],'projected',result)
        self.assertTrue(result['calibration_required']);self.assertFalse(result['production_admissible'])
        self.assertEqual(result['generator_inputs']['asset_catalog'][0]['status'],'buildable')
        self.assertEqual((n,a,t),before)
    def test_candidate_mode_does_not_bypass_missing_domains_or_source_identity(self):
        n,a,t=self.pending();a['profiles'][t['initialization']['profile_ref']]['parameter_domains']=[]
        self.assertEqual(project_generator_inputs(t,n,a,mode='calibration')['status'],'skip')
        n,a,t=self.pending();next(iter(a['assets'].values()))['native_sha256']='0'*64
        self.assertEqual(project_generator_inputs(t,n,a,mode='calibration')['status'],'skip')
    def test_invalid_mode_cannot_disable_readiness(self):
        n,a,t=self.pending()
        with self.assertRaises(ValueError):project_generator_inputs(t,n,a,mode='anything')

class CandidateBindingTests(unittest.TestCase):
    def test_candidate_resolution_keeps_all_parameter_guards(self):
        from tests.outer.test_resolution_domains import ResolutionDomainTests
        from task_proposer.bindings import validate_resolution
        inputs,value=ResolutionDomainTests().fixture(True);inputs['asset_catalog'][0]['status']='candidate_only'
        with self.assertRaises(ValueError):validate_resolution(value,inputs)
        validate_resolution(value,inputs,mode='calibration')
        value['config']['initialization_parameters'][0]['joints'][0]['range_rad_or_m']=[-.4,.1]
        with self.assertRaisesRegex(ValueError,'range'):validate_resolution(value,inputs,mode='calibration')
    def test_pipeline_mode_is_persisted_and_cannot_be_reopened_as_production(self):
        import tempfile,json
        from pathlib import Path
        from task_proposer.pipeline import ProposalPipeline
        from task_proposer.artifacts import read_ref
        from tests.outer.test_contracts import fixture
        with tempfile.TemporaryDirectory() as d:
            model=Path(d)/'model.json';model.write_text('{"model":"test-only"}')
            candidate=ProposalPipeline(Path(d)/'requests',model,allow_examples=True,binding_mode='calibration')
            request=candidate.start(fixture('01-inputs.json'),'example-batch-001')
            self.assertEqual(read_ref(request['input_ref'])['binding_mode'],'calibration')
            self.assertIn('Trusted orchestrator binding mode: calibration',read_ref(request['prompt'],json_value=False).decode())
            production=ProposalPipeline(Path(d)/'requests',model,allow_examples=True)
            with self.assertRaisesRegex(ValueError,'binding mode changed'):production.accept(request['request_id'],json.dumps(fixture('02-coverage.json')))

class CandidateAllocationTests(unittest.TestCase):
    def test_candidate_families_can_be_proposed_but_unavailable_families_stay_blocked(self):
        from task_proposer.scheduler import allocate_slots
        from tests.outer.test_contracts import fixture
        snapshot=fixture('01-inputs.json')
        for row in snapshot['task_space']['families']:row['capability_status']='candidate_only'
        self.assertEqual(allocate_slots(snapshot,[])['status'],'waiting_for_task_space')
        result=allocate_slots(snapshot,[],mode='calibration');self.assertEqual(result['status'],'allocated')
        blocked=result['slots'][0]['family'];next(r for r in snapshot['task_space']['families'] if r['family']==blocked)['capability_status']='unavailable'
        result=allocate_slots(snapshot,[],mode='calibration');self.assertNotIn(blocked,{r['family'] for r in result['slots']})
