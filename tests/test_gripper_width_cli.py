"""Only ephemeral loopback servers, synthetic adapters and simulated transport."""
import argparse
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/set-gripper-width.py"
spec = spec_from_file_location("width_cli", SCRIPT)
cli = module_from_spec(spec)
spec.loader.exec_module(cli)


class GripperWidthTests(unittest.TestCase):
    def test_invalid_width(self):
        for bad in ("", " ", "abc", "-0.1", "8.1", "nan", "inf"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                cli.opening_cm(bad)

    def test_lost_response_never_reposts(self):
        with patch.object(cli, "request", side_effect=[
                ({"session_id": "session", "backend": "mock"}, "instance"), ConnectionResetError()
        ]) as http:
            with self.assertRaises(ConnectionResetError):
                cli.set_width(12345, 3.5)
            self.assertEqual([call.args[1] for call in http.call_args_list], ["session", "manual/action"])

    def test_managed_session_cli_and_interlocks(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, ROBOL2L_MANAGED_SESSION="mock-session"):
            console = Console(Path(folder) / "console")
            runtime = StationRuntime(MockAdapter(), Path(folder) / "runtime")
            server = Server(("127.0.0.1", 0), hardware_handler(handler(console), runtime))
            threading.Thread(target=server.serve_forever, daemon=True).start()

            def run(*args, stdin=None):
                return subprocess.run([sys.executable, SCRIPT, "--port", str(server.server_port), *args],
                                      input=stdin, text=True, capture_output=True, timeout=10)
            try:
                for count, width in enumerate((3.5, 0, 8), 1):
                    result = run(stdin="3.5\n") if count == 1 else run(str(width))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("无实机动作", result.stdout)
                    self.assertEqual(runtime.adapter.gripper, width / 8)
                    self.assertEqual(runtime.adapter.executions, count)
                for paused, faulted in ((True, False), (True, True)):
                    runtime.paused, runtime.faulted = paused, faulted
                    self.assertNotEqual(run("2.25").returncode, 0)
                    self.assertEqual(runtime.adapter.executions, 3)
            finally:
                server.shutdown()
                server.server_close()
                runtime.close()
                console.shutdown()
