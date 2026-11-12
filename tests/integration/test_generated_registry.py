"""Opt-in native entry/reopen tests. No mocked simulator counts as runtime evidence."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS') == '1', 'requires explicit deployed MuJoCo runtime')
class GeneratedRegistryIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config=json.loads(Path(os.environ['TG_RUNTIME_CONFIG']).read_text())
        cls.runtime=Path(cls.config['aspire_root'])
        cls.python=cls.runtime/'.venv-libero/bin/python'
        cls.env=dict(os.environ, LIBERO_CONFIG_PATH=str(cls.runtime/'.libero'),
                     TG_BUNDLE_REGISTRY=cls.config['registry'], MUJOCO_GL='egl',
                     PYOPENGL_PLATFORM='egl', EGL_PLATFORM='device',
                     CUDA_VISIBLE_DEVICES=str(cls.config['gpu']),
                     MUJOCO_EGL_DEVICE_ID=str(cls.config['gpu']),
                     TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1')
        cls.output=Path(cls.config['output_root'])
        cls.output.mkdir(parents=True,exist_ok=True)

    def command(self, argv, logfile):
        with (self.output/logfile).open('w') as log:
            result=subprocess.run([str(x) for x in argv],env=self.env,stdout=log,stderr=subprocess.STDOUT)
        self.assertEqual(result.returncode,0,(self.output/logfile).read_text()[-4000:])

    def test_01_fresh_process_discovers_only_when_enabled(self):
        script='from cap_harness.libero.registry import LiberoSuiteRegistry; r=LiberoSuiteRegistry(); m=r.resolve("tg_g1_f02:0"); assert m.init_state_count >= 1; print(m.to_manifest_record())'
        self.command([self.python,'-c',script],'discovery.log')
        env=dict(self.env);env.pop('TG_BUNDLE_REGISTRY')
        result=subprocess.run([str(self.python),'-c',script],env=env,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)

    def test_02_official_cli_reset_and_render(self):
        program=self.output/'reset_only.py'
        program.write_text('observation = get_observation()\n'
                           'assert len(observation.cameras) > 0\n'
                           'for name in observation.cameras:\n'
                           '    image = observation.cameras[name].rgb\n'
                           '    assert len(image.shape) == 3 and image.shape[2] == 3\n'
                           '    assert max(image.flat) > min(image.flat)\n'
                           'print("RENDER_PIXELS_OK")\n')
        self.command([self.runtime/'.venv-libero/bin/cap-harness','run','--benchmark','libero-pro',
                      '--suite','tg_g1_f02','--task-id','0','--seed','1001',
                      '--program',program,'--output-root',self.output/'native-cli','--init-mode','seeded',
                      '--max-steps','1000','--camera-width','256','--camera-height','256','--no-videos'], 'native-cli.log')
        outcomes=list((self.output/'native-cli').rglob('outcome.json'))
        self.assertEqual(len(outcomes),1)
        outcome=json.loads(outcomes[0].read_text())
        self.assertTrue(outcome['program_ok'],outcome)
        self.assertFalse(outcome['task_success'], 'task must not be already complete')
        stdout=list((self.output/'native-cli').rglob('program.stdout'))
        self.assertEqual(len(stdout),1)
        self.assertIn('RENDER_PIXELS_OK',stdout[0].read_text())

    def test_03_original_fifteen_seed_registration_reopens(self):
        implementation=Path(self.config['implementation'])
        output=self.output/'registration'
        self.command([self.python,implementation/'tools/register_libero_family.py',
                      '--aspire-root',self.runtime,'--output-root',output,'--suite','tg_g1_f02',
                      '--task-id','0','--seeds','1001-1015','--gpu',self.config['gpu'],
                      '--family-id','g1_generated_f02','--camera-width','128','--camera-height','128'], 'registration.log')
        family=json.loads((output/'family.json').read_text())
        self.assertEqual([s['seed'] for s in family['seed_variants']],list(range(1001,1016)))
        receipt=json.loads((output/'registration.json').read_text())
        self.assertEqual(receipt['status'],'registered')
        self.assertEqual(len(receipt['reopened_samples']),15)

    def test_04_native_physics_measurements_on_generated_scene(self):
        output=self.output/'physics-measurements.json'
        self.command([self.python,'-m','tests.integration.audit_native_physics',
                      '--runtime-config',os.environ['TG_RUNTIME_CONFIG'],'--suite','tg_g1_f02',
                      '--seeds','1001-1020','--output',output],'physics-measurements.log')
        audit=json.loads(output.read_text())
        self.assertEqual(audit['status'],'measurements_collected')
        self.assertEqual(len(audit['seeds']),20)
        self.assertTrue(all(row['initial']['finite'] and not row['goal_at_reset'] for row in audit['seeds']))
        self.assertFalse(audit['profile_enabled'])

    def test_05_native_panda_pose_and_short_sweep(self):
        output=self.output/'panda-kinematics-witness.json'
        self.command([self.python,'-m','tests.integration.audit_panda_kinematics',
                      '--runtime-config',os.environ['TG_RUNTIME_CONFIG'],'--suite','tg_g1_f02',
                      '--output',output],'panda-kinematics.log')
        audit=json.loads(output.read_text())
        self.assertEqual(audit['pose']['status'],'pass')
        self.assertEqual(audit['sweep']['status'],'pass')
        self.assertTrue(audit['source_state_unchanged'])
        self.assertFalse(audit['profile_enabled'])

    def test_06_original_loop_prepares_a_native_fixture_handoff(self):
        output=self.output/'original-loop-bridge.json'
        self.command([self.python,'-m','tests.integration.audit_original_handoff',
                      '--runtime-config',os.environ['TG_RUNTIME_CONFIG'],'--output',output],
                      'original-loop-bridge.log')
        result=json.loads(output.read_text())
        self.assertEqual(result['phase'],'baseline')
        self.assertTrue(result['start_retry_idempotent'])
        self.assertEqual(result['dev_seeds'],list(range(1001,1016)))
        self.assertFalse(result['player_started'])

    def test_07_frozen_backend_imports_do_not_use_mutable_checkout(self):
        if 'frozen_implementation_root' not in self.config:self.skipTest('bridge fixture has no frozen code package')
        script=('from pathlib import Path; import sys; import task_generator.kinematics as k; '
                'import runtime_plugins.tg_generated_env as p; '
                f'root=Path({self.config["frozen_implementation_root"]!r}); '
                'assert Path(k.__file__).resolve().is_relative_to(root); '
                'assert Path(p.__file__).resolve().is_relative_to(root); '
                'assert sys.dont_write_bytecode; assert not list(root.rglob("*.pyc")); '
                'print("FROZEN_BACKEND_IMPORTS_OK")')
        result=subprocess.run([str(self.python),'-c',script],cwd=self.runtime,env=self.env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('FROZEN_BACKEND_IMPORTS_OK',result.stdout)

    def test_08_three_workers_check_independent_seeds_concurrently(self):
        output=self.output/'parallel-physics-measurements.json'
        self.command([self.python,'-m','tests.integration.audit_native_physics',
                      '--runtime-config',os.environ['TG_RUNTIME_CONFIG'],'--suite','tg_g1_f02',
                      '--seeds','1001-1020','--workers','3','--output',output],'parallel-physics.log')
        audit=json.loads(output.read_text());execution=audit['execution']
        self.assertEqual(execution['workers'],3)
        self.assertEqual(len(execution['observed_worker_pids']),3)
        self.assertGreaterEqual(execution['peak_ready_scenes'],2)
        self.assertLessEqual(execution['peak_ready_scenes'],3)
        self.assertEqual([r['seed'] for r in audit['seeds']],list(range(1001,1021)))
        self.assertFalse(audit['profile_enabled'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
