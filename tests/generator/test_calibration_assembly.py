"""Calibration metadata assembly tests; no physical evidence is manufactured."""
import copy,tempfile,unittest
from pathlib import Path
from task_proposer.artifacts import read_ref,seal
from task_generator.verifier import combine_checks
from tests.generator.test_frozen_delivery import bundle


class CalibrationAssemblyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        _,items=bundle(self.root);q=read_ref(items['qualification']);self.profile=q['profile'];self.source=read_ref(q['calibration'])
        self.good=self.source['good_cases'];self.bad=self.source['bad_cases'];self.registry=self.source['evidence_registry'];self.globals=[]
        for case in (self.good[0],self.good[20]):
            cfg=read_ref(case['config']);profile=read_ref(self.profile)
            report=combine_checks(case['task_id'],case['config']['sha256'],None,profile['id'],['native_model_fidelity'],[dict(check_id='native_model_fidelity',status='pass',required=True,profile_ref=profile['id'],measurements=[],evidence_refs=['fixture'],reason='synthetic offline assembly fixture')])
            self.globals.append(dict(task_id=case['task_id'],config=case['config'],build_manifest=case['build_manifest'],evidence=seal(self.root,report)))

    def assemble(self):
        from task_generator.calibration import assemble_calibration
        return assemble_calibration(self.profile,self.good,self.globals,self.bad,self.registry,self.root)

    def test_complete_two_by_twenty_and_global_controls_bind_without_enabling(self):
        before=read_ref(self.profile);result=self.assemble()
        self.assertEqual(result['status'],'pass');self.assertEqual(len(result['good_cases']),40)
        self.assertEqual(result['profile_sha256'],self.profile['sha256']);self.assertEqual(read_ref(self.profile),before)
        self.assertEqual({c['kind'] for c in result['bad_cases'] if 'kind' in c},{'ik_search_miss','path_search_miss'})

    def test_missing_duplicate_seed_or_missing_global_positive_is_rejected(self):
        for fault in ('short','duplicate','global'):
            with self.subTest(fault=fault):
                good=self.good;glob=self.globals
                if fault=='short':self.good=self.good[:-1]
                if fault=='duplicate':self.good=[*self.good[:-1],self.good[0]]
                if fault=='global':self.globals=self.globals[:-1]
                with self.assertRaises(ValueError):self.assemble()
                self.good=good;self.globals=glob

    def test_missing_negative_id_or_finite_search_miss_is_rejected(self):
        original=self.bad
        for fault in ('physics','ik_search_miss','path_search_miss'):
            with self.subTest(fault=fault):
                self.bad=[b for b in original if b.get('kind',b['check_id'])!=fault]
                with self.assertRaises(ValueError):self.assemble()
        self.bad=original

    def test_claimed_bad_status_must_equal_actual_check(self):
        self.bad=copy.deepcopy(self.bad);self.bad[0]['expected_status']='unknown'
        with self.assertRaises(ValueError):self.assemble()

    def test_unmeasured_other_negative_checks_stay_unknown_without_fake_evidence(self):
        self.bad=copy.deepcopy(self.bad)
        for case in self.bad:
            report=read_ref(case['evidence']);target=case['check_id'];other='oracle' if target=='physics' else 'physics'
            report['checks'].append(dict(check_id=other,status='unknown',required=True,profile_ref=report['checks'][0]['profile_ref'],measurements=[],evidence_refs=[],reason='not measured by this known-fault control'))
            case['evidence']=seal(self.root,report)
        self.assertEqual(self.assemble()['status'],'pass')

    def test_renamed_single_physical_config_does_not_supply_two_tasks(self):
        for case in self.good[20:]:
            cfg=read_ref(case['config']);cfg['initialization_parameters']=read_ref(self.good[0]['config'])['initialization_parameters'];case['config']=seal(self.root,cfg)
            build=read_ref(case['build_manifest']);build['config']=case['config'];build['task_fingerprint']=read_ref(self.good[0]['build_manifest'])['task_fingerprint'];case['build_manifest']=seal(self.root,build)
            report=read_ref(case['evidence']);report['config_hash']=case['config']['sha256'];case['evidence']=seal(self.root,report)
        with self.assertRaises(ValueError):self.assemble()


if __name__=='__main__':unittest.main()
