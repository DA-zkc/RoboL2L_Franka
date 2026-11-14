"""Non-rendering reconstruction for private Oracle workers only.

The original adapter's seeded reset, settling and controller stay intact. Its
RGB-D public observation conversion is not part of this private worker API.
No placeholder image or successful visual check is manufactured.
"""
import importlib
import os
from task_proposer.contracts import require


def cpu_worker_environment(environment):
    env=dict(environment)
    env.update(TG_NATIVE_CPU_ONLY="1",CUDA_VISIBLE_DEVICES='',MUJOCO_GL='disable')
    env.pop('MUJOCO_EGL_DEVICE_ID',None)
    return env


def headless_options(options):
    return dict(options,use_camera_obs=False,has_renderer=False,
                has_offscreen_renderer=False,camera_depths=False)


def assert_no_renderer(env):
    require(not env.has_renderer and not env.has_offscreen_renderer and not env.use_camera_obs,
            'CPU-only worker unexpectedly enabled rendering')
    require(getattr(env.sim,'_render_context_offscreen',None) is None
            and not getattr(env.sim,'render_contexts',()),
            'CPU-only worker created a rendering context')


def make_cpu_adapter(base,options):
    require(os.environ.get("TG_NATIVE_CPU_ONLY")=="1" and
            os.environ.get("CUDA_VISIBLE_DEVICES")=="" and
            "MUJOCO_EGL_DEVICE_ID" not in os.environ,
            "CPU-only adapter requires an explicitly GPU-disabled worker")
    adapter_module=importlib.import_module(base.__module__)
    wrapper=importlib.import_module(adapter_module._load_offscreen_render_env().__module__)
    # Robosuite 1.4 rewrites MUJOCO_GL to egl during import even when no
    # renderer is requested. Restore the explicit worker mode after imports;
    # actual renderer absence is enforced on the constructed native scene.
    os.environ["MUJOCO_GL"]="disable"
    def factory(**kwargs):
        env=wrapper.ControlEnv(**headless_options(kwargs))
        try:assert_no_renderer(env.env)
        except BaseException:
            env.close()
            raise
        return env
    class PhysicsWorkerAdapter(base):
        def get_observation(self):
            # reset() calls this after the unchanged native settling loop.
            # Oracle handlers consume native model/data, never RGB-D outputs.
            require(self._raw_observation is not None,'CPU worker has no native observation')
            return dict(self._raw_observation)
    require('env_factory' not in options,'worker environment factory must be source controlled')
    return PhysicsWorkerAdapter(**options,env_factory=factory)
