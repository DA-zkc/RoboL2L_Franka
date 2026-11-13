"""Bounded continuation must preserve collisions and the complete local interval."""
import os
import unittest
from tests.integration.test_native_necessary_local import NecessaryLocalWitnessTests


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS') == '1', 'requires native MuJoCo runtime')
class LightweightLocalApproachTests(unittest.TestCase):
    setUp = NecessaryLocalWitnessTests.setUp
    robot_scene = NecessaryLocalWitnessTests.robot_scene

    def test_small_joint_updates_reach_full_interval_without_random_restarts(self):
        from task_generator.local_witness import measure_local_approach
        c, g = self.robot_scene()
        before = c.data.qpos.copy()
        p = dict(self.p, max_joint_step=.001)
        r = measure_local_approach(c, g, 0, [0, 1, 2], parameters=p, heartbeat=lambda: None)
        self.assertEqual(r['local_path']['status'], 'pass')
        self.assertTrue(r['operation_interval']['complete_required_interval'])
        self.assertLessEqual(r['local_path']['ik_iterations'], 800)
        self.assertGreater(len(r['local_path']['segments']), 1)
        for segment in r['local_path']['segments']:
            self.assertEqual(segment['ik']['attempts_used'], 1)
            self.assertEqual(segment['execution']['status'], 'pass')
            self.assertEqual(segment['outward']['status'], 'pass')
        self.np.testing.assert_array_equal(c.data.qpos, before)

    def test_exhausted_budget_cannot_claim_complete_interval(self):
        from task_generator.local_witness import measure_local_approach
        c, g = self.robot_scene()
        r = measure_local_approach(c, g, 0, [0, 1, 2], parameters=dict(self.p, attempts=1, max_iterations=2), heartbeat=lambda: None)
        self.assertEqual(r['local_path']['status'], 'unknown')
        self.assertFalse(r['operation_interval']['complete_required_interval'])
        self.assertLessEqual(r['local_path']['ik_iterations'], 2)
        self.assertNotIn('retreat_qpos', r)

    def test_blocked_continuation_stops_without_claiming_unvisited_endpoint(self):
        from task_generator.local_witness import measure_local_approach
        c, g = self.robot_scene(True)
        r = measure_local_approach(c, g, 0, [0, 1, 2], parameters=self.p, heartbeat=lambda: None)
        self.assertEqual(r['key_poses']['status'], 'unknown')
        self.assertEqual(r['local_path']['status'], 'unknown')
        self.assertFalse(r['operation_interval']['complete_required_interval'])
        self.assertIn('collision', r['local_path']['reason'])
