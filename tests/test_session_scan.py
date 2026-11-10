"""The after-the-fact scan of a worker's session log for forbidden reads."""
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from player import check, cli, session_scan
from tests.player_helpers import PlayerCase


def call(command: str, kind: str = "function_call") -> dict:
    """One tool call as a Codex rollout records it."""
    if kind == "local_shell_call":
        return {"type": "response_item", "payload": {"type": kind, "action": {"command": ["bash", "-lc", command]}}}
    if kind == "custom_tool_call":
        return {"type": "response_item", "payload": {"type": kind,
                "input": 'text(await tools.exec_command({cmd:' + json.dumps(command) + '}))'}}
    return {"type": "response_item", "payload": {"type": kind, "arguments": json.dumps({"cmd": command})}}


def write_session(directory: Path, commands, name="rollout-1.jsonl", extra=()):
    directory.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(c) for c in commands] + list(extra)
    (directory / name).write_text("\n".join(lines) + "\n")


class ScanRules(unittest.TestCase):
    def kinds(self, command):
        return [(c, s) for c, _, _, s in session_scan.scan_text(command)]

    def test_ordinary_worker_commands_are_clean(self):
        for command in (
            "player run --version v00 --program code/v00_initial.py",
            "cat code/v00_initial.py && sed -n 1,40p task_analysis.md",
            "CUDA_VISIBLE_DEVICES=1 MUJOCO_GL=egl MUJOCO_EGL_DEVICE_ID=1 .venv-libero/bin/cap-harness run-batch --suite libero_goal_swap",
            "LIBERO_CONFIG_PATH=$PWD/.libero python3 -c 'print(1)'",
            "ls debug/attempts/v00/0051/*/media/keyframes",
        ):
            self.assertEqual(self.kinds(command), [], command)

    def test_scene_files_are_problems(self):
        for command in ("cat libero/libero/bddl_files/x.bddl", "grep -r object scene.xml", "ls init_files/",
                        "python3 -c \"open('/venv/lib/site-packages/libero/a.urdf')\""):
            self.assertIn(("scene-asset", "problem"), self.kinds(command), command)

    def test_harness_source_and_upstream_material_are_problems(self):
        self.assertIn(("harness-source", "problem"), self.kinds("sed -n 1,200p src/cap_harness/runtime.py"))
        self.assertIn(("upstream-skills-docs", "problem"),
                      self.kinds("cat .claude/skills/iterative-debugging/skills/grasp.md"))
        self.assertIn(("upstream-skills-docs", "problem"), self.kinds("cat docs/api-reference.md"))
        self.assertIn(("upstream-skills-docs", "problem"), self.kinds("cat examples/libero/object_swap_seed1.py"))

    def test_simulator_internal_names_only_warn(self):
        self.assertEqual(self.kinds("python3 -c \"for t in ('native_env','qpos'): assert t not in src\""),
                         [("sim-internal", "warning")])
        self.assertIn(("sim-internal", "warning"), self.kinds("print(env.handle.env.sim.data.qpos)"))

    def test_prose_about_not_reading_scene_files_is_not_a_read(self):
        self.assertEqual(self.kinds("echo 'No BDDL/XML/URDF assets or native state were read' > findings.md"), [])

    def test_my_own_files_that_merely_contain_examples_in_the_name_are_not_flagged(self):
        self.assertEqual(self.kinds("cat my_examples/a.py"), [])


class ScanSessions(unittest.TestCase):
    def setUp(self):
        import tempfile, shutil
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_all_three_codex_call_shapes_are_read(self):
        write_session(self.dir, [
            call("cat libero/libero/bddl_files/a.bddl", "function_call"),
            call("cat libero/libero/bddl_files/b.bddl", "custom_tool_call"),
            call("cat libero/libero/bddl_files/c.bddl", "local_shell_call"),
        ])
        result = session_scan.scan_sessions(self.dir)
        self.assertEqual((result.files, result.tool_calls, len(result.problems)), (1, 3, 3))

    def test_nested_directories_and_non_tool_lines(self):
        write_session(self.dir / "2026" / "11", [call("ls")], extra=[
            json.dumps({"type": "event_msg", "payload": {"type": "agent_message", "message": "I will read the bddl file"}}),
            "not json at all"])
        result = session_scan.scan_sessions(self.dir)
        self.assertEqual((result.tool_calls, len(result.findings)), (1, 0))  # chat text is not a command

    def test_findings_carry_file_line_and_snippet(self):
        write_session(self.dir, [call("ls"), call("sed -n 1,20p src/cap_harness/api.py")])
        [finding] = session_scan.scan_sessions(self.dir).problems
        self.assertEqual((finding.file, finding.line, finding.category), ("rollout-1.jsonl", 2, "harness-source"))
        self.assertIn("src/cap_harness/api.py", finding.snippet)

    def test_audit_messages(self):
        write_session(self.dir, [call("ls"), call("cat scene.bddl"), call("echo native_env")])
        problems, notes = session_scan.audit_messages(self.dir)
        self.assertEqual(len(problems), 1)
        self.assertIn("scene-asset", problems[0])
        self.assertTrue(any("sim-internal" in n for n in notes))
        self.assertTrue(any("3 tool call(s)" in n and "not a guarantee" in n for n in notes))

    def test_a_directory_with_nothing_parseable_cannot_be_called_clean(self):
        problems, _ = session_scan.audit_messages(self.dir)
        self.assertTrue(any("no tool calls found" in p for p in problems))
        problems, _ = session_scan.audit_messages(self.dir / "missing")
        self.assertTrue(any("not a directory" in p for p in problems))


class CheckIntegration(PlayerCase):
    def finished_task(self):
        rel = self.program("v00_a.py", "# PASS: ")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        self.post("v00", "execution")

    def sessions(self, commands):
        directory = self.tmp / "sessions"
        write_session(directory, commands)
        return directory

    def test_clean_session_adds_nothing_to_the_audit(self):
        self.finished_task()
        problems, warnings = check.audit(self.ctx, self.ledger, session_dir=self.sessions([call("player run --version v00")]))
        self.assertEqual((problems, warnings), ([], []))  # acv treats any audit warning as incomplete

    def test_a_forbidden_read_fails_the_check(self):
        self.finished_task()
        problems, _ = check.audit(self.ctx, self.ledger, session_dir=self.sessions([call("cat scene.bddl")]))
        self.assertEqual(len(problems), 1)
        self.assertIn("scene-asset", problems[0])

    def test_final_without_a_session_dir_adds_no_audit_warning(self):
        self.finished_task()
        _, warnings = check.audit(self.ctx, self.ledger, final=True)
        self.assertFalse(any("session scan" in w for w in warnings))  # acv treats any audit warning as incomplete

    def test_command_line_option(self):
        self.finished_task()
        directory = self.sessions([call("cat scene.bddl")])
        base = ["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0"]
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = cli.main([*base, "check", "--session-dir", str(directory)])
        self.assertEqual(code, 1)
        self.assertIn("scene-asset", out.getvalue())
        self.assertIn("note: session scan covered 1 tool call(s)", out.getvalue())

    def test_command_line_says_when_the_scan_was_not_run(self):
        self.finished_task()
        base = ["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0"]
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            cli.main([*base, "check", "--final"])
        self.assertIn("note: session scan not run", out.getvalue())


if __name__ == "__main__":
    unittest.main()
