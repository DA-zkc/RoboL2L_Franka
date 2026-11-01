"""Exercise host-process termination with no simulator or model invocation."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

from actor.cli import call, prepare


class LifecycleTests(unittest.TestCase):
    def test_sigterm_reaps_worker_and_releases_run_lock(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "run"
            prepare(project / "configs/smoke.json", root)
            for terminate in (True, False):
                p = subprocess.Popen([sys.executable, "-m", "actor", "serve", "--root", str(root)],
                                     cwd=project, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                child = None
                try:
                    ready = json.loads(p.stdout.readline())
                    self.assertTrue(ready.get("ready"), ready)
                    child = ready["worker_pid"]
                    if terminate:
                        p.send_signal(signal.SIGTERM)
                    else:
                        status = call(root, {"op": "status"})
                        self.assertTrue(status["ok"], status)
                        self.assertEqual(status["result"]["budget"]["episodes"], 0)
                        self.assertTrue(call(root, {"op": "shutdown"})["ok"])
                    self.assertEqual(p.wait(timeout=10), 143 if terminate else 0)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(child, 0)
                finally:
                    if p.poll() is None:
                        p.kill(); p.wait()
                    if child:
                        try:
                            os.killpg(child, signal.SIGTERM)
                        except ProcessLookupError:
                            pass
                    p.stdout.close(); p.stderr.close()


if __name__ == "__main__":
    unittest.main()
