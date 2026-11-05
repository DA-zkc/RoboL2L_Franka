"""P-AC-P contract tests using the collaborator's fake Player worker only."""
import json
from pathlib import Path
from unittest.mock import patch

from acv import campaign
from acv.storage import read, seal
from player import check, context
from player.gate import record_post
from tests.player_helpers import PlayerCase


class CoachCycleTests(PlayerCase):
    def setUp(self):
        super().setUp()
        (self.task / "task_analysis.md").unlink()
        self.cycle = self.tmp / "private-coach"
        self.guided = self.tmp / "fresh-player"
        campaign.freeze(self.cycle, self.ctx, "gpt-6-astra", "high")
        (self.task / "task_analysis.md").write_text("scene analysis")
        self.candidate_path = self.tmp / "candidate.json"
        self.candidate = {"guidance": {"strategic": "Check prerequisites before selecting a trial.",
                                       "tactical": "Use competing observed outcomes to select a diagnostic step."},
                          "reconstruction": ["Fixture stages"], "diagnosis": "Fixture bottleneck",
                          "audit": "PRIVATE_COACH_AUDIT", "predictions": [
                              {"trigger": "new task", "behavior": "check", "evidence": "public receipt"},
                              {"trigger": "uncertain result", "behavior": "diagnose", "evidence": "public receipt"}]}
        self.candidate_path.write_text(json.dumps(self.candidate))

    def finish(self):
        rel = self.program("v00.1_initial.py", "# PASS: 51,52,53,66,67\n# SOURCE_SOLUTION_MARKER")
        self.pre_a("v00.1"); self.pre_b("v00.1", rel); self.launch("v00.1", rel); self.post("v00.1")
        full = "code/v00_initial.py"
        (self.task / full).write_bytes((self.task / rel).read_bytes())
        self.pre_a("v00"); self.pre_b("v00", full); self.launch("v00", full); self.post("v00")
        (self.task / "fix_code.py").write_bytes((self.task / full).read_bytes())
        self.launch("unseen")
        record_post(self.ctx, self.ledger, "unseen", "none",
                    "## What the results show\nBoth fake unseen seeds passed.\n## Residual failure regime\nNo physical claim from this fixture.\n")
        (self.task / "findings.md").write_text("Offline fixture findings, not an experiment.")
        (self.task / "skill_report.json").write_text('{}')
        (self.task / "task_reflection.md").write_text("\n".join(
            "## " + title + "\n" + "This is a sufficiently detailed public reflection from an offline artificial fixture."
            for title in check.REFLECTION_SECTIONS))

    def test_preserves_all_prompts_and_defaults_to_third(self):
        self.assertEqual(len(list((campaign.PACKAGE / "prompts").glob("*.md"))), 5)
        self.assertEqual(read(self.cycle / "protocol.json")["prompt"], "03-branch")
        self.assertEqual((self.cycle / "coach/prompt.md").read_bytes(), campaign.DEFAULT_PROMPT.read_bytes())
        package = Path(read(self.cycle / "baseline-handoff.json")["package"])
        self.assertIn("OFFICIAL TEMPLATE worker", package.read_text())
        self.assertNotIn("Assistant Coach guidance", package.read_text())

    def test_only_two_skills_reach_fresh_player_and_no_worker_is_launched(self):
        self.finish()
        with patch("player.gate.run_version", side_effect=AssertionError("must not run")):
            result = campaign.stage(self.cycle, self.candidate_path, self.guided)
        task = self.guided / "libero-pro/libero_goal_swap/task_3"
        self.assertEqual(list((task / "code").iterdir()), [])
        self.assertFalse((task / "fix_code.py").exists())
        self.assertFalse((task / "player_events.jsonl").exists())
        text = Path(result["package"]).read_text()
        for value in self.candidate["guidance"].values(): self.assertIn(value, text)
        self.assertIn("PRE-A", text)
        self.assertIn("OFFICIAL TEMPLATE worker", text)
        self.assertNotIn("PRIVATE_COACH_AUDIT", text)
        self.assertNotIn("SOURCE_SOLUTION_MARKER", text)
        self.assertEqual(read(self.guided / "campaign.json"), read(self.run_root / "campaign.json"))
        self.assertEqual(result["model_contract"], {"id": "gpt-6-astra", "reasoning_effort": "high"})
        self.assertFalse(result["actual_agent_session_verified"])

    def test_learning_and_unseen_counts_are_separate(self):
        self.finish()
        result = campaign.summary(self.ctx)
        self.assertEqual(result["learning_episode_results"], 4)
        self.assertEqual(result["unseen_episode_results"], 2)
        self.assertEqual(result["requested_version_episodes"], 6)
        self.assertEqual(result["missing_episode_results"], 0)

    def test_missing_post_or_final_records_cannot_feed_coach(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            campaign.index(self.cycle)
        self.finish()
        (self.task / "task_reflection.md").unlink()
        with self.assertRaisesRegex(ValueError, "reflection"):
            campaign.index(self.cycle)

    def test_changed_sealed_history_is_rejected(self):
        self.finish(); campaign.index(self.cycle)
        (self.task / "findings.md").write_text("Changed after sealing")
        with self.assertRaisesRegex(ValueError, "sealed content"):
            campaign.stage(self.cycle, self.candidate_path, self.guided)
        self.assertFalse(self.guided.exists())

    def test_changed_recorded_evidence_is_rejected(self):
        self.finish()
        (self.task / "task_analysis.md").write_text("Changed source observation")
        with self.assertRaisesRegex(ValueError, "source evidence changed"):
            campaign.index(self.cycle)

    def test_changed_shared_skills_or_player_inputs_are_rejected(self):
        path = self.aspire / ".claude/skills/iterative-debugging/skills/new.md"
        path.parent.mkdir(); path.write_text("An unapproved skill promotion")
        with self.assertRaisesRegex(ValueError, "shared skills changed"):
            campaign.contract(self.cycle)

    def test_existing_guided_directory_is_never_overwritten(self):
        self.finish(); self.guided.mkdir()
        user_file = self.guided / "manual.txt"; user_file.write_text("keep me")
        with self.assertRaisesRegex(ValueError, "must be new"):
            campaign.stage(self.cycle, self.candidate_path, self.guided)
        self.assertEqual(user_file.read_text(), "keep me")

    def test_rejects_invalid_candidate_without_preparing_player(self):
        self.finish()
        self.candidate["guidance"]["program"] = "source code"
        self.candidate_path.write_text(json.dumps(self.candidate))
        with self.assertRaisesRegex(ValueError, "exactly two"):
            campaign.stage(self.cycle, self.candidate_path, self.guided)
        self.assertFalse(self.guided.exists())

    def test_report_is_read_only_and_detects_guidance_tampering(self):
        self.finish(); result = campaign.stage(self.cycle, self.candidate_path, self.guided)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.tmp.rglob('*') if p.is_file()}
        report = campaign.report(self.cycle)
        self.assertEqual(report["guided"]["totals"]["launches"], 0)
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.tmp.rglob('*') if p.is_file()})
        ctx = context.build(**result["player"])
        (ctx.task_dir / "meta_guidance.md").write_text("changed")
        with self.assertRaisesRegex(ValueError, "handoff changed"):
            campaign.report(self.cycle)

    def test_sealed_files_reject_symlink_and_changed_retry(self):
        target = self.tmp / "sealed.json"; seal(target, {"a": 1}); seal(target, {"a": 1})
        with self.assertRaisesRegex(ValueError, "sealed content"):
            seal(target, {"a": 2})
        alias = self.tmp / "alias.json"; alias.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "symlink"):
            seal(alias, {"a": 1})
