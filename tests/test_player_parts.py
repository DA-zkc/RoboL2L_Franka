"""Lint, record parsing, ledger views, the CLI and prompt staging."""
import io
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from player import cli, context, lint, records
from player.journal import LedgerError, assemble, canonical, digest, file_ref, render_attempts, render_journal
from player.versions import parse
from tests.player_helpers import PRE_A, PlayerCase, pre_b_text, risks_json

REAL_ASPIRE = Path(__file__).resolve().parents[2] / "ASPIRE"


class LintRules(unittest.TestCase):
    rules = lint.load_rules(None)

    def problems(self, source):
        return lint.lint_source(source, self.rules)

    def test_clean_program(self):
        src = "import math\nstate = get_robot_state()\nx = [abs(v) for v in range(3)]\nresult = {'x': x}\n"
        self.assertEqual(self.problems(src), [])

    def test_global_and_friends(self):
        self.assertIn("Global", self.problems("def f():\n    global x\n    x = 1\n")[0])
        self.assertTrue(any("ImportFrom" in p for p in self.problems("from math import pi\n")))
        self.assertTrue(any("With" in p for p in self.problems("with open('x') as f:\n    pass\n")))

    def test_imports(self):
        self.assertTrue(any("numpy" in p for p in self.problems("import numpy\n")))
        self.assertTrue(any("aliasing" in p for p in self.problems("import math as m\n")))
        self.assertEqual(self.problems("import math\n"), [])

    def test_private_names_and_attributes(self):
        self.assertTrue(any("underscore" in p for p in self.problems("_x = 1\n")))
        self.assertTrue(any("private" in p for p in self.problems("a = b._c\n")))

    def test_builtins_outside_the_whitelist_would_raise_nameerror(self):
        found = self.problems("a = isinstance(1, int)\nb = getattr(a, 'x')\nraise RuntimeError('x')\n")
        self.assertEqual(len(found), 3)  # int is whitelisted; isinstance, getattr, RuntimeError are not
        joined = " ".join(found)
        for name in ("isinstance", "getattr", "RuntimeError"):
            self.assertIn(name, joined)

    def test_locally_defined_names_that_shadow_builtins_are_fine(self):
        self.assertEqual(self.problems("def type(x):\n    return x\nresult = type(1)\n"), [])
        self.assertEqual(self.problems("input = 3\nresult = input\n"), [])

    def test_embodiment_default_is_rejected_at_execution(self):
        bad = "step(RobotAction({'primary': ArmCommand('joint_position', q)}))\n"
        self.assertTrue(any("embodiment" in p for p in self.problems(bad)))
        good = "step(RobotAction({'primary': ArmCommand('joint_position', q, embodiment=state.embodiment)}))\n"
        self.assertEqual(self.problems(good), [])
        self.assertEqual(self.problems("t = Trajectory(a, b, c, d, e, f, 'primary', None, 'libero')\n"), [])
        self.assertTrue(any("Trajectory" in p for p in self.problems("t = Trajectory(a, b, c, d, e, f)\n")))
        self.assertEqual(self.problems("t = Trajectory(*args, **kw)\n"), [])

    def test_embodiment_rule_is_skipped_for_the_robosuite_benchmark(self):
        bad = "step(RobotAction({'primary': ArmCommand('joint_position', q)}))\n"
        self.assertTrue(lint.lint_source(bad, self.rules))
        self.assertEqual(lint.lint_source(bad, self.rules, check_embodiment=False), [])

    def test_syntax_error(self):
        self.assertIn("syntax error", self.problems("def (:\n")[0])

    @unittest.skipUnless((REAL_ASPIRE / "src/cap_harness/runtime.py").is_file(), "needs the ASPIRE checkout")
    def test_real_runtime_rules_agree_with_the_vendored_copy(self):
        real = lint.load_rules(str(REAL_ASPIRE))
        self.assertEqual(real.source, "aspire-runtime")
        self.assertEqual(real.safe_builtins, self.rules.safe_builtins)
        self.assertEqual(real.allowed_imports, self.rules.allowed_imports)
        self.assertEqual(set(real.forbidden_nodes), set(self.rules.forbidden_nodes))
        self.assertEqual(real.constructors, self.rules.constructors)

    @unittest.skipUnless((REAL_ASPIRE / "src/cap_harness/runtime.py").is_file(), "needs the ASPIRE checkout")
    def test_real_validator_has_the_last_word(self):
        real = lint.load_rules(str(REAL_ASPIRE))
        self.assertEqual(lint.lint_source("result = 1\n", real), [])
        self.assertTrue(lint.lint_source("global x\n", real))


class RecordParsing(unittest.TestCase):
    def test_sections_ignore_fenced_headings(self):
        found = records.sections("## A\ntext\n```\n## not a heading\n```\n## B\nmore")
        self.assertEqual(set(found), {"a", "b"})

    def test_pre_b_rejects_each_malformed_risk(self):
        source = "print('CHECKPOINT gap 1')"
        cases = [
            (risks_json(cost="expensive"), "cost must be"),
            (risks_json(cost="motion"), "needs ticks"),
            (risks_json(cost="motion", ticks=40), "needs a fallback"),
            (risks_json(checkpoint="missing_label"), "does not appear in the program"),
            (risks_json(prediction="x"), "'prediction' must be a real sentence"),
            (risks_json(id="has space"), "id must match"),
            ([{**risks_json()[0], "colour": "red"}], "unknown keys"),
            ([], "list 1 to 6"),
            (risks_json() * 2, "duplicate id"),
        ]
        for risks, message in cases:
            with self.assertRaises(records.RecordError, msg=message) as ctx:
                records.parse_pre_b(pre_b_text(risks), source)
            self.assertIn(message, " | ".join(ctx.exception.problems))

    def test_a_checkpoint_label_with_a_space_is_refused_with_a_usable_example(self):
        with self.assertRaises(records.RecordError) as ctx:
            records.parse_pre_b(pre_b_text(risks_json(checkpoint="execution statuses")),
                                "print('CHECKPOINT execution statuses ok')")
        message = " | ".join(ctx.exception.problems)
        self.assertIn("no spaces", message)
        self.assertIn("for example 'execution_statuses'", message)
        # the suggested label is accepted once the program prints it too
        records.parse_pre_b(pre_b_text(risks_json(checkpoint="execution_statuses")),
                            "print('CHECKPOINT execution_statuses ok')")

    def test_pre_b_accepts_motion_cost_with_ticks_and_fallback(self):
        risk = risks_json(cost="motion", ticks=60, fallback="skip the re-detect and use the first estimate")
        parsed = records.parse_pre_b(pre_b_text(risk), "print('CHECKPOINT gap 1')")
        self.assertEqual(parsed["risks"][0]["ticks"], 60)

    def test_no_checkpoint_is_allowed_when_existing_outputs_suffice(self):
        parsed = records.parse_pre_b(pre_b_text(risks_json(checkpoint=None)), "result = {}")
        self.assertIsNone(parsed["risks"][0]["checkpoint"])

    def test_template_placeholders_do_not_count(self):
        self.assertTrue(records.blank("<fill in>"))
        self.assertTrue(records.blank("TODO"))
        self.assertFalse(records.blank("a real sentence here"))


class LedgerViews(PlayerCase):
    def run_one(self):
        rel = self.program("v00_a.py", "# PASS: 51,52,53\n# STDOUT: CHECKPOINT gap n=1")
        self.pre_a("v00")
        self.pre_b("v00", rel)
        self.launch("v00", rel)
        self.post("v00")

    def test_views_are_generated_deterministically_from_the_ledger(self):
        self.run_one()
        events = self.ledger.read()
        self.assertEqual((self.task / "learning_journal.md").read_text(), render_journal(events, self.ctx.meta))
        self.assertEqual((self.task / "attempts.jsonl").read_text(), render_attempts(events, self.ctx.meta))

    def test_journal_is_chronological_and_complete(self):
        self.run_one()
        text = (self.task / "learning_journal.md").read_text()
        order = [text.index(x) for x in ("PRE-A approach", "PRE-B risk review", "run started",
                                          "run finished", "POST results vs predictions")]
        self.assertEqual(order, sorted(order))
        self.assertIn("| R1 |", text)

    def test_attempt_record_carries_everything_a_coach_needs(self):
        self.run_one()
        [line] = [json.loads(x) for x in (self.task / "attempts.jsonl").read_text().splitlines()]
        self.assertEqual(line["schema_version"], 2)
        self.assertEqual(line["task"], {"benchmark": "libero-pro", "suite": "libero_goal_swap", "task_id": 3})
        self.assertEqual(line["status"], "closed")
        self.assertEqual(line["approach"]["relation"], "first")
        self.assertEqual(line["risk_review"]["risks"][0]["id"], "R1")
        self.assertEqual(line["outcome"]["all_success"], True)
        self.assertEqual(line["checkpoints"]["51"][0]["label"], "gap")
        self.assertEqual(line["post"]["verdicts"][0]["verdict"], "hit")

    def test_headings_inside_a_body_do_not_break_the_journal_structure(self):
        self.run_one()
        text = (self.task / "learning_journal.md").read_text()
        self.assertNotIn("\n## What I know", text)
        self.assertIn("### What I know", text)

    def test_evidence_must_be_a_real_file_inside_the_task(self):
        with self.assertRaises(LedgerError):
            file_ref(self.task, "../outside.txt")
        with self.assertRaises(LedgerError):
            file_ref(self.task, "debug")
        link = self.task / "link.json"
        link.symlink_to(self.task / "task_analysis.md")
        with self.assertRaisesRegex(LedgerError, "symlink"):
            file_ref(self.task, "link.json")
        self.assertEqual(file_ref(self.task, str(self.task / "task_analysis.md"))["path"], "task_analysis.md")


class HistoricalLedger(PlayerCase):
    def legacy_events(self):
        events = []
        for index, (version, relation) in enumerate((("v00.1", "first"), ("v00", "promoted"))):
            event = {
                "schema_version": 1, "index": index,
                "previous": events[-1]["hash"] if events else "",
                "time": "2026-11-01T00:00:00+00:00", "kind": "pre_a", "version": version,
                "data": {"targets": "initial", "relation": relation,
                         "based_on": [{"path": "task_analysis.md", "sha256": "0" * 64}],
                         "text": PRE_A.format(change="first program").strip()},
            }
            event["hash"] = digest(canonical(event))
            events.append(event)
        return events

    def write_events(self, events):
        self.ledger.path.write_bytes(b"".join(canonical(e) + b"\n" for e in events))

    def test_schema_one_views_keep_the_original_bytes_and_read_only_audit(self):
        from player import check
        events = self.legacy_events()
        self.write_events(events)
        journal = render_journal(events, self.ctx.meta)
        attempts = render_attempts(events, self.ctx.meta)
        # Golden digests from the UTF-8 source of the schema-1 renderer at main 47c3524.
        self.assertEqual(digest(journal.encode()), "2362f385054f210b444e64adce87f29982ca2c0268fbe2099bfd2e0f2212d4c8")
        self.assertEqual(digest(attempts.encode()), "434d3f3c513c605e2a9067079241e5108ed23bab26ce11daf4701ad4a7f72d57")
        (self.task / "learning_journal.md").write_text(journal)
        (self.task / "attempts.jsonl").write_text(attempts)
        before = {p.name: p.read_bytes() for p in self.task.iterdir() if p.is_file()}
        self.assertEqual(self.ledger.read(), events)
        self.assertEqual([a["kind"] for a in assemble(events).values()], ["gate", "full"])
        self.assertEqual(check.audit(self.ctx, self.ledger), ([], []))
        self.assertEqual({p.name: p.read_bytes() for p in self.task.iterdir() if p.is_file()}, before)

    def test_schema_one_cannot_append_resume_or_launch_a_probe(self):
        from player.gate import run_probe, run_version
        self.write_events(self.legacy_events())
        before = self.ledger.path.read_bytes()
        with self.assertRaisesRegex(LedgerError, "schema-1.*read-only"):
            self.ledger.append("probe", None, {})
        with patch("player.gate._execute") as execute:
            with self.assertRaisesRegex(LedgerError, "schema-1.*read-only"):
                run_version(self.ctx, self.ledger, "v01", "code/v01_x.py")
            with self.assertRaisesRegex(LedgerError, "schema-1.*read-only"):
                run_probe(self.ctx, self.ledger, "code/probe_x.py", "Is a new observation needed?", None)
            execute.assert_not_called()
        self.assertEqual(self.ledger.path.read_bytes(), before)

    def test_mixed_and_unknown_schemas_are_rejected_even_with_valid_hashes(self):
        for schema, message in ((2, "mixed ledger schemas"), (3, "unsupported ledger schema"),
                                (True, "unsupported ledger schema")):
            with self.subTest(schema=schema):
                events = self.legacy_events()
                events[-1]["schema_version"] = schema
                events[-1]["hash"] = digest(canonical({k: v for k, v in events[-1].items() if k != "hash"}))
                self.write_events(events)
                with self.assertRaisesRegex(LedgerError, message):
                    self.ledger.read()


class ProbeCommand(PlayerCase):
    def test_probe_logs_question_and_run_dirs_and_is_not_a_version(self):
        from player.gate import GateRefused, run_probe
        rel = self.program("probe_scene.py", "# STDOUT: x")
        with self.assertRaisesRegex(GateRefused, "what this probe is meant"):
            run_probe(self.ctx, self.ledger, rel, "why", None)
        with self.assertRaisesRegex(GateRefused, "development seeds only"):
            run_probe(self.ctx, self.ledger, rel, "Does the handle sit above the rim?", 66)
        self.assertEqual(run_probe(self.ctx, self.ledger, rel, "Does the handle sit above the rim?", None), 0)
        [probe] = [e for e in self.ledger.read() if e["kind"] == "probe"]
        self.assertEqual(len(probe["data"]["run_dirs"]), 1)
        self.assertEqual(assemble(self.ledger.read()), {})
        # a probe that breaks a rule still runs: it costs seconds, not a version
        warn = self.program("probe_dead_branch.py", body="if x:\n    step(RobotAction({'p': ArmCommand('m', q)}))\nresult = {}\n")
        self.assertEqual(run_probe(self.ctx, self.ledger, warn, "Does the starter still run unchanged?", None), 0)
        last = [e for e in self.ledger.read() if e["kind"] == "probe"][-1]
        self.assertTrue(any("embodiment" in w for w in last["data"]["lint_warnings"]))
        self.assertEqual([e for e in self.ledger.read() if e["kind"] == "lint_block"], [])
        with self.assertRaisesRegex(GateRefused, "probe_<slug>"):
            run_probe(self.ctx, self.ledger, self.program("v00_x.py"), "A long enough question here", None)

    def test_a_changed_probe_is_cited_again_and_both_contents_are_kept(self):
        from player import check
        from player.gate import run_probe
        question = "Does the handle sit above the rim?"
        rel = self.program("probe_scene.py", "# STDOUT: first")
        self.assertEqual(run_probe(self.ctx, self.ledger, rel, question, None), 0)
        first_text = (self.task / rel).read_text()
        self.program("probe_scene.py", "# STDOUT: second")
        second_text = (self.task / rel).read_text()
        self.assertNotEqual(first_text, second_text)
        self.assertEqual(run_probe(self.ctx, self.ledger, rel, question, None), 0)
        first, second = [e["data"] for e in self.ledger.read() if e["kind"] == "probe"]
        self.assertNotEqual(first["program"]["sha256"], second["program"]["sha256"])
        # the earlier run can still show what it ran
        self.assertEqual((self.task / first["program_snapshot"]).read_text(), first_text)
        self.assertEqual((self.task / second["program_snapshot"]).read_text(), second_text)
        # the earlier citation is superseded, so the audit has nothing to say about the probe
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertFalse([p for p in problems if "probe_scene.py" in p], problems)

    def test_the_audit_names_a_probe_edited_after_its_last_citation(self):
        from player import check
        from player.gate import run_probe
        rel = self.program("probe_scene.py", "# STDOUT: first")
        self.assertEqual(run_probe(self.ctx, self.ledger, rel, "Does the handle sit above the rim?", None), 0)
        self.program("probe_scene.py", "# STDOUT: edited and never run again")
        problems, _ = check.audit(self.ctx, self.ledger)
        self.assertTrue(any("probe_scene.py" in p and "edited after the last record" in p for p in problems), problems)


class CommandLine(PlayerCase):
    def invoke(self, *argv, stdin=""):
        base = ["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0"]
        out, err = io.StringIO(), io.StringIO()
        with patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(out), redirect_stderr(err):
            code = cli.main([*base, *argv])
        return code, out.getvalue(), err.getvalue()

    def test_end_to_end_through_the_command_line(self):
        rel = self.program("v00_a.py", "# PASS: 51,52,53")
        code, out, _ = self.invoke("pre-a", "--version", "v00", "--targets", "initial",
                                   "--based-on", "task_analysis.md", stdin=PRE_A.format(change="first program"))
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["relation"], "first")
        code, out, err = self.invoke("run", "--version", "v00", "--program", rel)
        self.assertEqual(code, 2)
        self.assertIn("no PRE-B", err)
        code, out, _ = self.invoke("pre-b", "--version", "v00", "--program", rel, stdin=pre_b_text())
        self.assertEqual(code, 0, out)
        code, _, err = self.invoke("run", "--version", "v00", "--program", rel)
        self.assertEqual(code, 0, err)
        code, out, err = self.invoke("check")
        self.assertEqual(code, 1)
        self.assertIn("no POST", out)
        verdicts = [{"id": "R1", "verdict": "hit", "evidence": [self.evidence("v00")]}]
        body = ("## What the results show\nAll development seeds passed.\n## Verdicts\n```json\n" + json.dumps(verdicts)
                + "\n```\n## Not predicted\nnone\n## Root cause\nnone\n"
                "## Ablation decision\nSkip: each main choice was isolated by an earlier pair of versions.\n")
        code, out, err = self.invoke("post", "--version", "v00", "--root-cause", "none", stdin=body)
        self.assertEqual(code, 0, err)
        code, out, _ = self.invoke("check")
        self.assertEqual((code, out.strip().splitlines()[-1]), (0, "OK"))
        code, out, _ = self.invoke("summary")
        self.assertEqual(json.loads(out)["totals"]["full_versions"], 1)
        self.assertNotIn("gate_iterations", json.loads(out)["totals"])

    def test_decimal_version_is_explained_without_a_traceback(self):
        code, _, error = self.invoke("pre-a", "--version", "v00.1", "--targets", "initial",
                                    "--based-on", "task_analysis.md", stdin=PRE_A.format(change="first program"))
        self.assertEqual(code, 2)
        self.assertIn("historical read-only", error)

    def test_based_on_accumulates_when_the_flag_is_repeated(self):
        self.program("v00_a.py", "# PASS: 51")
        (self.task / "extra.md").write_text("more evidence")
        code, out, _ = self.invoke("pre-a", "--version", "v00", "--targets", "initial", "--based-on",
                                   "task_analysis.md", "--based-on", "extra.md", stdin=PRE_A.format(change="first program"))
        self.assertEqual(code, 0, out)
        a = assemble(self.ledger.read())["v00"]["pre_a"]
        self.assertEqual([r["path"] for r in a["based_on"]], ["task_analysis.md", "extra.md"])

    def test_post_rejects_a_root_cause_outside_the_vocabulary(self):
        with self.assertRaises(SystemExit):
            with redirect_stderr(io.StringIO()):
                self.invoke("post", "--version", "v00", "--root-cause", "bad luck")

    def test_lint_command(self):
        rel = self.program("v00_bad.py", body="global x\n")
        code, out, _ = self.invoke("lint", "--program", str(self.task / rel))
        self.assertEqual(code, 1)
        self.assertIn("Global", out)

    def test_missing_context_is_explained(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["--aspire-root", str(self.aspire), "check"])
        self.assertEqual(code, 2)
        self.assertIn("--run-root", err.getvalue())


class PromptStaging(PlayerCase):
    def test_worker_and_coordinator_share_terminal_rule_without_per_mode_cap(self):
        worker = cli.stage_worker(self.ctx, "worker").read_text()
        cli.stage_coordinator(self.aspire, self.run_root)
        coordinator = (self.run_root / "player-prompts/coordinator.txt").read_text()
        for text in (worker, coordinator):
            self.assertIn("no per-mode version cap", text)
            self.assertNotIn("at most three versions per mode", text)
            self.assertNotIn("Keep the official per-mode limit", text)
            self.assertNotIn('"3 versions per mode, 8 in total"', text)
            self.assertIn("all eight complete development versions", text)
            self.assertIn("task_success", text)
            self.assertIn("program_ok", text)
            self.assertIn("POST", text)
            self.assertIn("incomplete", text)
            self.assertIn("meaningless trials", text)
            self.assertIn("one-variable ablation", text)
            self.assertIn("after unseen has been launched", text)

    def test_coordinator_then_worker_freezes_new_campaign_once(self):
        root = self.tmp / "coordinator-first"
        root.mkdir()
        (root / "campaign.json").write_bytes((self.run_root / "campaign.json").read_bytes())
        cli.stage_coordinator(self.aspire, root)
        ctx = context.build(aspire_root=self.aspire, run_root=root, **self.ctx.meta, gpu="0")
        prompt = cli.stage_worker(ctx, "worker").read_text()
        self.assertIn("SKILL_LIBRARY_SHA: e3b0c44298fc1c14", prompt)

    def test_historical_template_and_library_content_never_enters_default_prompt(self):
        workflow = cli.workflow(self.aspire)
        marker = "HISTORICAL_EXPERIENCE_PAYLOAD"
        (workflow / "subagent-prompt.md").write_text(marker)
        (workflow / "skills").mkdir(exist_ok=True)
        (workflow / "skills/grasp.md").write_text(marker)
        with (workflow / "scripts/dispatch.py").open("a") as handle:
            handle.write("\n# " + marker + "\n")
        text = cli.stage_worker(self.ctx, "worker").read_text()
        self.assertNotIn(marker, text)
        self.assertNotIn("skills/grasp.md", text)
        self.assertNotIn("scripts/campaign.py", text)
        self.assertNotIn("{{", text)
        self.assertIn("one-variable ablations", text)

    def test_worker_prompt_is_neutral_and_contains_the_player_protocol(self):
        code, = [cli.main(["--aspire-root", str(self.aspire), "--run-root", str(self.run_root),
                           "--benchmark", "libero-pro", "--suite", "libero_goal_swap", "--task-id", "3",
                           "--gpu", "0", "dispatch", "worker"])]
        self.assertEqual(code, 0)
        text = (self.run_root / "player-prompts/worker_libero_goal_swap_3.txt").read_text()
        self.assertTrue(text.startswith("# RoboL2L Player assignment"))
        self.assertNotIn("OFFICIAL TEMPLATE", text)
        self.assertIn("SKILL_LIBRARY_DIR:", text)
        self.assertIn("one-variable ablations", text)
        self.assertIn("pre-a --version", text)
        self.assertNotIn("{{PLAYER_COMMAND}}", text)
        self.assertIn("--task-id 3 --gpu 0", text)
        self.assertEqual(text.count("## Initial Learning Plan and Adaptive Exploration"), 1)
        plan = records.sections(text)["initial learning plan and adaptive exploration"]
        for heading in ("Build a task-level learning roadmap", "Plan progressively", "Learn and revise", "Record"):
            self.assertIn("### " + heading, plan)
        self.assertIn("task_analysis.md", plan)
        self.assertRegex(plan, r"Before (?:the first|any) `player probe` or `player run`")
        self.assertIn("initial snapshot", plan)
        self.assertIn("PRE-A", plan)
        self.assertIn("POST", plan)
        replacements = records.sections(text)["what changes in the text above"]
        self.assertIn("all development seeds", replacements)
        self.assertRegex(replacements, r"[Oo]verrides? .*first-seed rule")
        self.assertTrue((self.run_root / "player-prompts/worker_libero_goal_swap_3.txt.provenance.json").is_file())
        with self.assertRaises(cli.CliError):
            cli.stage_worker(self.ctx, "worker")

    def test_the_shell_function_in_the_prompt_survives_awkward_paths(self):
        cli.main(["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                  "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0", "dispatch", "worker"])
        text = (self.run_root / "player-prompts/worker_libero_goal_swap_3.txt").read_text()
        line = next(x for x in text.splitlines() if x.startswith("player() {"))
        script = (line + "\nplayer pre-a --version v00 --targets initial --based-on task_analysis.md <<'PRE'\n"
                  + PRE_A.format(change="first program") + "PRE\n")
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["recorded"], "PRE-A")

    def test_a_task_note_goes_last_and_only_to_workers(self):
        note = self.tmp / "note.md"
        note.write_text("# Smoke run\nstop early\n")
        base = ["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0"]
        self.assertEqual(cli.main([*base, "dispatch", "worker", "--note", str(note)]), 0)
        text = (self.run_root / "player-prompts/worker_libero_goal_swap_3.txt").read_text()
        self.assertTrue(text.rstrip().endswith("stop early"))
        receipt = json.loads((self.run_root / "player-prompts/worker_libero_goal_swap_3.txt.provenance.json").read_text())
        self.assertIn(str(note), receipt["source_sha256"])
        with redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main([*base, "dispatch", "verify", "--note", str(note)]), 2)

    def test_verifier_prompt_is_official_and_unchanged(self):
        cli.main(["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "--benchmark", "libero-pro",
                  "--suite", "libero_goal_swap", "--task-id", "3", "--gpu", "0", "dispatch", "verify"])
        text = (self.run_root / "player-prompts/verify_libero_goal_swap_3.txt").read_text()
        self.assertEqual(text, "OFFICIAL TEMPLATE verify\n")

    def test_coordinator_overlay(self):
        cli.main(["--aspire-root", str(self.aspire), "--run-root", str(self.run_root), "coordinator"])
        text = (self.run_root / "player-prompts/coordinator.txt").read_text()
        self.assertTrue(text.startswith("# RoboL2L experiment coordinator"))
        self.assertNotIn("official main-agent-prompt.md", text)
        self.assertNotIn("{{PLAYER_COMMAND}}", text)
        self.assertIn("RUN_ROOT:", text)
        overlay = text.split("# Player overlay for the coordinator", 1)[1]
        self.assertIn("Override the instruction", overlay)
        self.assertIn("first development seed", overlay)
        self.assertIn("all development seeds", overlay)
        self.assertIn("task_analysis.md", overlay)
        self.assertRegex(overlay, r"Before (?:the first|any) `player probe` or `player run`")
        self.assertIn("PRE-A/POST", overlay)

    def test_every_prompt_is_english_and_uses_only_known_subcommands(self):
        import re
        prompts = Path(cli.PACKAGE, "prompts")
        self.assertEqual(sorted(p.name for p in prompts.iterdir() if p.is_file()),
                         ["api-contract.md", "artifact-contract.md", "coordinator-base.md", "coordinator.md",
                          "player.md", "reflection.md", "worker-base.md"])
        known = {"pre-a", "pre-b", "run", "post", "probe", "check", "summary", "lint", "dispatch", "coordinator", "skills-check"}
        for path in prompts.glob("*.md"):
            text = path.read_text()
            self.assertFalse(re.search(r"[\u4e00-\u9fff]", text), path.name)
            for match in re.finditer(r"(?m)^player\s+(?:--\S+\s+\S+\s+)*([a-z][a-z-]+)", text):
                self.assertIn(match.group(1), known, f"{path.name}: {match.group(0)}")


class Versions(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse("v00.12", legacy=True).kind, "gate")
        self.assertEqual(parse("v00").kind, "full")
        self.assertEqual(parse("v07").kind, "full")
        self.assertEqual(parse("unseen").kind, "unseen")
        for bad in ("v0", "v00.0", "v00.1", "v00.12", "v08", "v01.1", "V01", "v00.", "v-1"):
            with self.assertRaises(ValueError, msg=bad):
                parse(bad)


if __name__ == "__main__":
    unittest.main()
