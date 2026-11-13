"""Actual model export preserves massless fixed-frame inertia after placement."""
import os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace

@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo runtime')
class NativeExportInertiaTests(unittest.TestCase):
    def test_fixed_massless_and_massive_frames_keep_actual_inertia(self):
        import mujoco
        from runtime_plugins.tg_generated_env.native_export import export_native_model
        from task_generator.importers.native_check import compare_models
        xml='<mujoco><worldbody><body name="fixed" pos=".3 0 0"><body name="moving"><joint name="hinge"/><geom type="box" size=".02 .03 .04" mass=".2"/></body></body><body name="massive" pos="-.3 0 0"><geom type="box" size=".02 .03 .04" mass=".4"/></body></worldbody></mujoco>'
        for placed in (False,True):
            model=mujoco.MjModel.from_xml_string(xml)
            if placed:
                model.body_pos[1]=[.1,-.2,.9];model.body_quat[1]=[.9238795325112867,0,0,.3826834323650898]
            inner=SimpleNamespace(model=SimpleNamespace(get_xml=lambda:xml),sim=SimpleNamespace(model=SimpleNamespace(_model=model,body_name2id=lambda name:mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_BODY,name))))
            with tempfile.TemporaryDirectory() as tmp:
                refs=export_native_model(inner,Path(tmp)/'export',[tmp]);exported=mujoco.MjModel.from_xml_path(refs[0]['path'])
                result=compare_models(model,exported)
                self.assertEqual(result['status'],'pass',[r for r in result['checks'] if not r['pass']])
                self.assertEqual(float(exported.body_mass[1]),0.)
                self.assertEqual(exported.body_inertia[1].tolist(),[0.,0.,0.])
