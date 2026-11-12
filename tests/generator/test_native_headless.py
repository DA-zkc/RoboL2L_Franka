import unittest
from types import SimpleNamespace

class HeadlessTests(unittest.TestCase):
    def test_cpu_environment_cannot_inherit_gpu_visibility(self):
        from task_generator.native_headless import cpu_worker_environment
        original={'CUDA_VISIBLE_DEVICES':'3','MUJOCO_GL':'egl','MUJOCO_EGL_DEVICE_ID':'3'}
        env=cpu_worker_environment(original)
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'')
        self.assertEqual(env['MUJOCO_GL'],'disable')
        self.assertNotIn('MUJOCO_EGL_DEVICE_ID',env)
        self.assertEqual(original['CUDA_VISIBLE_DEVICES'],'3')

    def test_physics_options_retained_and_camera_options_disabled(self):
        from task_generator.native_headless import headless_options,assert_no_renderer
        options=headless_options(dict(control_freq=20,controller='JOINT_POSITION',horizon=1000,camera_names=['agentview'],camera_depths=True))
        self.assertEqual(options['controller'],'JOINT_POSITION')
        self.assertEqual(options['control_freq'],20)
        for key in ('has_renderer','has_offscreen_renderer','use_camera_obs','camera_depths'):
            self.assertIs(options[key],False)
        env=SimpleNamespace(has_renderer=False,has_offscreen_renderer=False,use_camera_obs=False,sim=SimpleNamespace(_render_context_offscreen=None,render_contexts=[]))
        assert_no_renderer(env)
        env.sim._render_context_offscreen=object()
        with self.assertRaises(ValueError):assert_no_renderer(env)

    def test_cpu_worker_context_requests_headless_without_changing_profile(self):
        from contextlib import contextmanager
        from unittest.mock import patch
        from task_generator.native_parallel_context import open_worker_context
        payload=dict(build_manifest={},runtime_lock={},seed=1002,profile_ref={},artifact_root='/unused',active_profile={'physics':{'max_penetration_m':.003}},task_id='t',config_hash='h',budget_spec={'cpu_only_workers':True})
        child=SimpleNamespace(config={'definition':{'task_id':'t'}},build={'config':{'sha256':'h'}},profile={})
        calls=[]
        @contextmanager
        def opened(*args,**kwargs):
            calls.append(kwargs)
            yield child
        with patch('task_generator.native_context.open_native_context',opened):
            with open_worker_context(payload) as context:
                self.assertEqual(context.profile,payload['active_profile'])
        self.assertIs(calls[0]['rendering'],False)

    def test_unverified_initializer_cannot_claim_cpu_only_gpu_discount(self):
        from task_generator.native_parallel import NativePool
        with self.assertRaisesRegex(ValueError,'non-rendering worker initializer'):
            NativePool(initializer='other:rendering_initializer',payload={},heartbeat=lambda:None,budget={'cpu_only_workers':True})
