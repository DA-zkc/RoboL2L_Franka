"""Run explicitly: needs permission to create local user/network namespaces."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from actor.cli import environment
from actor.storage import read
from actor.sandbox import analyze, command
from actor.wire import encode, decode

CONFIG = read(Path(__file__).resolve().parents[1] / "configs/smoke.json")
environment(CONFIG)


class BoundaryTests(unittest.TestCase):
    def test_offline_python_has_arrays_but_no_host_files_or_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            (w / "evidence").mkdir()
            (w / "evidence/data.json").write_text('{"value":4}')
            (w / "analysis.py").write_text('''import json, os, socket
import numpy as np
from pathlib import Path
assert not Path('/home/solution/AgenticRSI').exists()
assert not Path('/home/solution/.codex').exists()
assert socket.if_nameindex() == [(1, 'lo')]
assert 'OPENAI_API_KEY' not in os.environ
try:
    Path('evidence/data.json').write_text('changed')
    raise AssertionError('evidence was writable')
except OSError:
    pass
x = json.loads(Path('evidence/data.json').read_text())['value']
Path('answer.json').write_text(json.dumps({'sum':int(np.arange(x).sum())}))
print('analysis-ok')
''')
            r = analyze(w, "analysis.py")
            self.assertEqual(r["returncode"], 0, r)
            self.assertEqual(read(w / "answer.json"), {"sum": 6})

    def test_cap_worker_receives_typed_feedback_and_returns_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp)
            (w / "program.py").write_text("def main():\n    state=get_robot_state()\n    if state['value']==42:\n        return {'status':'observed','answer':state['value']}\nresult=main()\n")
            p = subprocess.Popen(command(w, ["-u", "-m", "actor.worker"], cap_root=CONFIG["cap_root"]),
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                p.stdin.write(json.dumps({"tools": ["get_robot_state"], "program": "/workspace/program.py"})+'\n'); p.stdin.flush()
                line = p.stdout.readline()
                if not line:
                    self.fail(p.stderr.read())
                q = json.loads(line)
                self.assertEqual(q["tool"], "get_robot_state")
                p.stdin.write(json.dumps({"value": encode({"value": 42})})+'\n'); p.stdin.flush()
                result = json.loads(p.stdout.readline())
                self.assertTrue(result["ok"], result)
                self.assertEqual(decode(result["result"])["answer"], 42)
                self.assertEqual(p.wait(timeout=5), 0)
            finally:
                if p.poll() is None: p.kill(); p.wait()
                p.stdin.close(); p.stdout.close(); p.stderr.close()


if __name__ == "__main__":
    unittest.main()
