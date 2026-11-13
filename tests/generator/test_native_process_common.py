import os
import sys
import tempfile
import unittest
from pathlib import Path

class NativeProcessTests(unittest.TestCase):
    def test_child_failure_preserves_diagnostics_and_never_returns_success(self):
        from task_generator.native_process import run_serial
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'process';beats=[]
            with self.assertRaises(ValueError):run_serial([sys.executable,'-c','raise SystemExit(7)'],cwd=tmp,env=os.environ.copy(),folder=folder,heartbeat=lambda:beats.append(1))
            self.assertTrue((folder/'exit.json').is_file());self.assertTrue(beats)
