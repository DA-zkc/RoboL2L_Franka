import hashlib
import tempfile
import unittest
from pathlib import Path

class PlayerGpuSandboxTests(unittest.TestCase):
    def test_backend_limits_device_nodes_and_preserves_program_and_lease(self):
        from task_generator import player_gpu_sandbox as m
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);executor=root/'bwrap';executor.write_bytes(b'fixture')
            sandbox=dict(executor=dict(path=str(executor),sha256=hashlib.sha256(b'fixture').hexdigest()),
                read_paths=[str(root/'runtime')],devices=['/dev/nvidia1','/dev/nvidiactl','/dev/dri/card2'],
                cuda_visible_devices='GPU-911c8766-af3a-a2bd-1c0a-cfb078e61661',egl_device_id=0)
            req=dict(compute_sandbox=sandbox,work='/work',runtime_root='/runtime')
            cmd,fds=m.backend_command(req,['python','native'],'/work/code/v00.py',11,12,(13,14))
            self.assertEqual(cmd[-2:],['python','native'])
            self.assertEqual(set(fds),{11,12,13,14})
            self.assertIn('--cap-drop',cmd);self.assertIn('ALL',cmd)
            self.assertNotIn('/dev/nvidia0',cmd)
            self.assertNotIn('/',cmd)
            i=cmd.index('--bind-fd');self.assertEqual(cmd[i+1:i+3],['11','/work'])
            i=cmd.index('--ro-bind-fd');self.assertEqual(cmd[i+1:i+3],['12','/work/code/v00.py'])
            i=cmd.index('--sync-fd');self.assertEqual(cmd[i+1],'14')
            executor.write_bytes(b'drift')
            with self.assertRaises(ValueError):m.backend_command(req,['python'],'/work/code/v00.py',11,12,(13,14))

    def test_mounts_reject_root_and_private_audit_ancestors(self):
        from task_generator import player_gpu_sandbox as m
        for path in ('/','/root','/mnt','/tmp'):
            with self.subTest(path=path),self.assertRaises(ValueError):m.validate_read_path(path)

    def test_probe_queries_card_identity_rather_than_render_node(self):
        from task_generator.player_gpu_sandbox import _EGL_PROBE
        import ctypes,io,json,types
        from unittest.mock import patch
        def query(n,devices,count):
            devices[0]=123;count._obj.value=1;return 1
        def string(device,enum):
            return {0x3233:b'/dev/dri/card2',0x3377:b'/dev/dri/renderD129'}.get(enum)
        lib=types.SimpleNamespace(eglGetProcAddress=lambda name:query if name==b'eglQueryDevicesEXT' else string)
        fake=types.SimpleNamespace(**{name:getattr(ctypes,name) for name in ('c_void_p','c_uint','c_int','c_char_p','POINTER','byref')})
        fake.CDLL=lambda name:lib
        fake.CFUNCTYPE=lambda *args:lambda fn:fn
        output=io.StringIO()
        with patch.dict('os.environ',CUDA_VISIBLE_DEVICES='GPU-test',TG_ASSIGNED_GPU_UUID='GPU-test'),patch.dict('sys.modules',ctypes=fake),patch('subprocess.check_output',return_value='GPU-test, bus'),patch('os.path.exists',return_value=False),patch('sys.stdout',output):
            exec(_EGL_PROBE,{})
        self.assertEqual(json.loads(output.getvalue())['devices'],[dict(egl_index=0,drm_device='/dev/dri/card2')])

    def test_interpreter_closure_includes_intermediate_venv_link(self):
        from task_generator import player_gpu_sandbox as m
        fn=getattr(m,'interpreter_dependencies',None)
        self.assertTrue(callable(fn),'intermediate interpreter link closure missing')
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);runtime=root/'runtime/bin';source=root/'source/bin'
            runtime.mkdir(parents=True);source.mkdir(parents=True)
            (runtime/'python').symlink_to(source/'python');(source/'python').symlink_to('/usr/bin/python3')
            self.assertIn(str(source),fn(runtime/'python'))
