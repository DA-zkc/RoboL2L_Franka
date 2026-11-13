"""Invalid initial seeds must not spend time on target search or appear qualified."""
import unittest
from types import SimpleNamespace
from task_generator.verifier import combine_checks,classify_outcome

class InitialOracleGateTests(unittest.TestCase):
    def test_failed_or_unknown_initial_checks_defer_every_oracle_with_evidence(self):
        from task_generator.native_verifier_child import deferred_oracle_checks
        plan=[SimpleNamespace(kind='grasp'),SimpleNamespace(kind='key_poses'),SimpleNamespace(kind='grasp')]
        for state in ('fail','unknown'):
            initial=[dict(check_id='initial_hold_stability',status=state,required=True,profile_ref='v',measurements=[],evidence_refs=['native:actual-hold'],reason='actual_initial_hold_unstable')]
            deferred=deferred_oracle_checks(plan,initial,'v')
            self.assertEqual({c['check_id'] for c in deferred},{'oracle.grasp','oracle.key_poses'})
            self.assertTrue(all(c['status']=='unknown' and c['required'] for c in deferred))
            self.assertTrue(all(c['evidence_refs']==['native:actual-hold'] for c in deferred))
            report=combine_checks('t','a'*64,3,'v',['initial_hold_stability','oracle.grasp','oracle.key_poses'],initial+deferred)
            self.assertEqual(report['status'],state)
            self.assertEqual(classify_outcome(report),'resample_seed')
    def test_passed_initial_checks_do_not_bypass_oracles(self):
        from task_generator.native_verifier_child import deferred_oracle_checks
        initial=[dict(check_id='initial_hold_stability',status='pass',required=True,evidence_refs=['native:actual-hold'])]
        self.assertIsNone(deferred_oracle_checks([SimpleNamespace(kind='grasp')],initial,'v'))
