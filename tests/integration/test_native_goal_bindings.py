"""Native positive/negative witness acceptance; no substitute fixture truth.

TG_NATIVE_GOAL_CASES points at a JSON array of real native cases. Every enabled
family must have a positive case and at least three named bad cases. Each case
specifies bundle, seed, native joint state edits and/or control actions (optionally multiple phases) and
expected success. This file does not generate positive state witnesses.
"""
import importlib
import json
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1' and os.environ.get('TG_NATIVE_GOAL_CASES'), 'requires deployed native goal witness cases')
class NativeGoalBindingTest(unittest.TestCase):
    def test_actual_positive_and_bad_cases(self):
        import numpy as np
        from runtime_plugins.tg_generated_env import native_benchmark
        from runtime_plugins.tg_generated_env.native_domain import register_native_problem
        register_native_problem()
        package=native_benchmark().__name__.rsplit('.',1)[0]
        wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
        cases=json.loads(Path(os.environ['TG_NATIVE_GOAL_CASES']).read_text())
        enabled=set(os.environ.get('TG_NATIVE_GOAL_FAMILIES','F01,F02,F03').split(','))
        self.assertEqual({c['family'] for c in cases},enabled)
        for family in enabled:
            rows=[c for c in cases if c['family']==family]
            self.assertTrue(any(c['expected_success'] for c in rows),family+' positive witness missing')
            self.assertGreaterEqual(sum(not c['expected_success'] for c in rows),3,family+' bad witnesses missing')
            self.assertEqual(len({c['name'] for c in rows}),len(rows))
        for case in cases:
            with self.subTest(family=case['family'],case=case['name']):
                wrapper=wrapper_type(bddl_file_name=str(Path(case['bundle'])/'task.bddl'),camera_heights=64,camera_widths=64)
                try:
                    wrapper.seed(case['seed']);wrapper.reset();env=wrapper.env
                    self.assertEqual(env._tg['config']['definition']['family'],case['family'])
                    phases=case.get('phases',[case])
                    for phase in phases:
                        for name,qpos in phase.get('joint_qpos',{}).items():env.sim.data.set_joint_qpos(name,qpos)
                        for name,qvel in phase.get('joint_qvel',{}).items():env.sim.data.set_joint_qvel(name,qvel)
                        env.sim.forward()
                        # Explicit state installation is an observed native
                        # state, including an irreversible lift/grasp bad phase.
                        env.observe_generated_goal()
                        for action in phase.get('actions',[]):wrapper.step(np.asarray(action,dtype=float))
                        result=env.observe_generated_goal()
                        if 'phase_success' in phase:self.assertEqual(result['success'],phase['phase_success'])
                    self.assertEqual(result['success'],case['expected_success'],result)
                    if 'expected_conditions' in case:self.assertEqual(result['condition_values'],case['expected_conditions'])
                    before=env._tg_bridge.tracker.frame
                    for _ in range(20):self.assertEqual(env._check_success(),case['expected_success'])
                    self.assertEqual(env._tg_bridge.tracker.frame,before)
                    wrapper.reset();self.assertFalse(env._check_success(),'reset must clear terminal and history state')
                finally:wrapper.close()


if __name__=='__main__':unittest.main(verbosity=2)
