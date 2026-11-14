import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

class NativeHeadlessSDKTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("robosuite") and importlib.util.find_spec("cap_harness"), "native SDK required")
    def test_sdk_import_cannot_break_explicit_cpu_worker(self):
        root = str(Path(__file__).resolve().parents[2])
        code = "import sys; sys.path.insert(0, " + repr(root) + "); "
        code += "import os; from task_generator.native_headless import cpu_worker_environment; os.environ.update(cpu_worker_environment(dict(os.environ))); os.environ.pop(\"MUJOCO_EGL_DEVICE_ID\",None); "
        code += "import robosuite; from cap_harness.libero.adapter import LiberoAdapter; from task_generator.native_headless import make_cpu_adapter; adapter=make_cpu_adapter(LiberoAdapter,{}); assert os.environ[\"MUJOCO_GL\"]==\"disable\"; assert os.environ[\"CUDA_VISIBLE_DEVICES\"]==\"\"; print(\"CPU_ADAPTER_READY\")"
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CPU_ADAPTER_READY", result.stdout)
