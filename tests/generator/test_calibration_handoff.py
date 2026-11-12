"""Handoff metadata checks; fixtures are not native calibration evidence."""
import tempfile
import unittest
from pathlib import Path
from task_proposer.artifacts import seal, read_ref


class PolicyHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.profile = seal(self.root, {'id': 'v', 'enabled': True})
        self.calibration = seal(self.root, {
            'status': 'pass', 'profile_sha256': self.profile['sha256'], 'profile_ref': 'v',
            'good_cases': [{'seed': 1002}, {'seed': 1003}],
        })
        self.prepared = seal(self.root, {
            'profile': self.profile, 'preflight_seed': 1001,
            'goal_controls': seal(self.root, {'profile': self.profile}),
            'registration_closure': seal(self.root, {'fixture': 'original-closure'}),
        })
        self.evaluation = seal(self.root, {'unseen_seeds': [2001, 2002]})

    def test_policy_excludes_calibration_preflight_and_all_reserved_seeds(self):
        from task_generator.calibration_handoff import production_policy
        ref = production_policy(self.prepared, self.calibration, self.evaluation,
                                self.root, selection_rng_seed=17, excluded_seeds=[9])
        policy = read_ref(ref)
        self.assertEqual(policy['excluded_seeds'], [9, 1001, 1002, 1003])
        self.assertEqual(policy['excluded_eval_seeds'], [2001, 2002])
        self.assertEqual(policy['profile'], self.profile)
        self.assertEqual(policy['selection_rng_seed'], 17)

    def test_profile_version_mismatch_cannot_create_production_policy(self):
        from task_generator.calibration_handoff import production_policy
        changed = read_ref(self.calibration); changed['profile_sha256'] = 'different'
        with self.assertRaisesRegex(ValueError, 'profile'):
            production_policy(self.prepared, seal(self.root, changed), self.evaluation,
                              self.root, selection_rng_seed=17)

    def test_evaluation_seeds_already_used_for_calibration_are_rejected(self):
        from task_generator.calibration_handoff import production_policy
        with self.assertRaisesRegex(ValueError, 'overlap'):
            production_policy(self.prepared, self.calibration,
                              seal(self.root, {'unseen_seeds': [1002]}),
                              self.root, selection_rng_seed=17)

    def test_incomplete_calibration_cannot_publish_runtime(self):
        from task_generator.calibration_handoff import prepare_production_runtime
        report = seal(self.root, {'status': 'pending', 'phase': 'calibration'})
        with self.assertRaisesRegex(ValueError, 'complete calibration'):
            prepare_production_runtime(report, {}, self.root / 'handoff')
        self.assertFalse((self.root / 'handoff').exists())

    def test_negative_and_reopen_control_seeds_are_also_isolated(self):
        from task_generator.calibration_handoff import production_policy
        record = read_ref(self.calibration)
        record['bad_cases'] = [{'seed': 3001}]
        reopen = seal(self.root, {'schema_version': 'native_global_reopen_v1',
                                  'samples': [{'seed': 1001}, {'seed': 4001}]})
        record['evidence_registry'] = {'reopen': reopen}
        calibration = seal(self.root, record)
        policy = read_ref(production_policy(self.prepared, calibration, self.evaluation,
                                            self.root, selection_rng_seed=17))
        self.assertEqual(policy['excluded_seeds'], [1001, 1002, 1003, 3001, 4001])
        for seed in (3001, 4001):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, 'overlap'):
                production_policy(self.prepared, calibration,
                                  seal(self.root, {'unseen_seeds': [seed]}),
                                  self.root, selection_rng_seed=17)

    def test_unselected_sampling_history_cannot_leak_into_production_or_evaluation(self):
        from task_generator.calibration_handoff import production_policy
        record = read_ref(self.calibration)
        history = seal(self.root, {
            'schema_version': 'native_calibration_sampling_history_v1',
            'samples': [{'seed': 5001, 'status': 'unknown'},
                        {'seed': 5002, 'status': 'fail'},
                        {'seed': 5003, 'status': 'pass'}],
        })
        record['evidence_registry'] = {'sampling_history': history}
        calibration = seal(self.root, record)
        policy = read_ref(production_policy(self.prepared, calibration, self.evaluation,
                                           self.root, selection_rng_seed=17))
        self.assertEqual(policy['excluded_seeds'], [1001, 1002, 1003, 5001, 5002, 5003])
        for seed in (5001, 5002, 5003):
            with self.subTest(seed=seed), self.assertRaisesRegex(ValueError, 'overlap'):
                production_policy(self.prepared, calibration,
                                  seal(self.root, {'unseen_seeds': [seed]}),
                                  self.root, selection_rng_seed=17)
