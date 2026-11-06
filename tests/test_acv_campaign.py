"""P-AC-P contract tests using the collaborator's fake Player worker only."""
import copy
import json
from pathlib import Path
from unittest.mock import patch

from acv import campaign
from acv.storage import read, seal
from player import check, context, skill_library
from player.gate import record_post
from player.versions import LEARNING_PROTOCOL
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

    def finish(self, version="v00", targets="initial"):
        full = self.program(f"{version}_initial.py", "# PASS: 51,52,53,66,67\n# SOURCE_SOLUTION_MARKER")
        self.pre_a(version, targets=targets); self.pre_b(version, full); self.launch(version, full); self.post(version)
        (self.task / "fix_code.py").write_bytes((self.task / full).read_bytes())
        self.launch("unseen")
        record_post(self.ctx, self.ledger, "unseen", "none",
                    "## What the results show\nBoth fake unseen seeds passed.\n## Residual failure regime\nNo physical claim from this fixture.\n")
        (self.task / "findings.md").write_text("Offline fixture findings, not an experiment.")
        (self.task / "skill_report.json").write_text(json.dumps({
            "schema_version": 1, **self.ctx.meta,
            "skill_library_sha": skill_library.load(self.ctx)["skill_library_sha"],
            "consulted": [], "proposed_edits": [], "proposed_new": []}))
        (self.task / "task_reflection.md").write_text("\n".join(
            "## " + title + "\n" + "This is a sufficiently detailed public reflection from an offline artificial fixture."
            for title in check.REFLECTION_SECTIONS))

    def test_preserves_prior_prompts_and_defaults_to_purposeful_interaction(self):
        self.assertEqual({p.stem for p in (campaign.PACKAGE / "prompts").glob("*.md")},
                         {"01-reflect", "02-prioritize", "03-branch", "04-gate", "05-budget", "06-purposeful-interaction"})
        self.assertEqual(read(self.cycle / "protocol.json")["prompt"], "06-purposeful-interaction")
        self.assertEqual(read(self.cycle / "protocol.json")["learning_protocol"], LEARNING_PROTOCOL)
        self.assertEqual(read(self.cycle / "baseline-handoff.json")["learning_protocol"], LEARNING_PROTOCOL)
        self.assertEqual((self.cycle / "coach/prompt.md").read_bytes(), campaign.DEFAULT_PROMPT.read_bytes())
        package = Path(read(self.cycle / "baseline-handoff.json")["package"])
        self.assertIn("Initial Learning Plan", package.read_text())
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
        self.assertIn("Initial Learning Plan", text)
        self.assertNotIn("PRIVATE_COACH_AUDIT", text)
        self.assertNotIn("SOURCE_SOLUTION_MARKER", text)
        self.assertEqual(context.read_campaign(self.guided), context.read_campaign(self.run_root))
        self.assertEqual(skill_library.load(context.build(**result["player"])), skill_library.load(self.ctx))
        self.assertEqual(result["model_contract"], {"id": "gpt-6-astra", "reasoning_effort": "high"})
        self.assertFalse(result["actual_agent_session_verified"])
        self.assertEqual(result["learning_protocol"], LEARNING_PROTOCOL)

    def test_learning_and_unseen_counts_are_separate(self):
        self.finish()
        result = campaign.summary(self.ctx)
        self.assertEqual(result["learning_episode_results"], 3)
        self.assertEqual(result["unseen_episode_results"], 2)
        self.assertEqual(result["requested_version_episodes"], 5)
        self.assertEqual(result["missing_episode_results"], 0)

    def test_worker_configuration_is_frozen_and_guided_change_is_rejected(self):
        self.assertEqual(read(self.cycle / "protocol.json")["campaign"]["seed_workers"], 4)
        self.finish()
        campaign.stage(self.cycle, self.candidate_path, self.guided)
        path = self.guided / "campaign.json"
        settings = read(path)
        self.assertEqual(settings["seed_workers"], 4)
        settings["seed_workers"] = 15
        path.write_text(json.dumps(settings))
        with self.assertRaisesRegex(ValueError, "handoff changed"):
            campaign.report(self.cycle)
        path = self.run_root / "campaign.json"
        settings = read(path)
        settings["seed_workers"] = 15
        path.write_text(json.dumps(settings))
        with self.assertRaisesRegex(ValueError, "campaign settings changed"):
            campaign.contract(self.cycle)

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

    def test_unselected_historical_skills_do_not_change_empty_inputs(self):
        path = self.aspire / ".claude/skills/iterative-debugging/skills/new.md"
        path.parent.mkdir(); path.write_text("An unapproved skill promotion")
        campaign.contract(self.cycle)
        self.assertEqual(skill_library.load(self.ctx)["files"], {})

    def test_changed_frozen_skill_snapshot_is_rejected(self):
        (skill_library.snapshot_path(self.ctx) / "new.md").write_text("An unapproved skill promotion")
        with self.assertRaisesRegex(ValueError, "frozen skill library"):
            campaign.contract(self.cycle)

    def test_guided_input_tampering_is_rejected(self):
        self.finish()
        ready = campaign.stage(self.cycle, self.candidate_path, self.guided)
        guided = context.build(**ready["player"])
        (skill_library.snapshot_path(guided) / "leak.md").write_text("An old solution")
        with self.assertRaisesRegex(ValueError, "frozen skill library"):
            campaign.report(self.cycle)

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

    def test_unsupported_skills_are_valid_findings_but_not_dispatchable(self):
        self.finish()
        for missing in (("strategic",), ("tactical",), ("strategic", "tactical")):
            with self.subTest(missing=missing):
                candidate = copy.deepcopy(self.candidate)
                for slot in missing:
                    candidate["guidance"][slot] = f"NO_SUPPORTED_{slot.upper()}_SKILL"
                candidate["predictions"] = candidate["predictions"][:2 - len(missing)]
                campaign.validate_candidate(candidate)
                self.candidate_path.write_text(json.dumps(candidate))
                with self.assertRaisesRegex(ValueError, "not ready for Player dispatch"):
                    campaign.stage(self.cycle, self.candidate_path, self.guided)
                self.assertFalse(self.guided.exists())
                self.assertFalse((self.cycle / "coach/candidate.json").exists())
                self.assertFalse((self.cycle / "guidance.md").exists())

    def test_marker_with_invented_predictions_cannot_dispatch(self):
        self.finish()
        self.candidate["guidance"]["strategic"] = "NO_SUPPORTED_STRATEGIC_SKILL"
        self.candidate_path.write_text(json.dumps(self.candidate))
        with self.assertRaisesRegex(ValueError, "prediction"):
            campaign.stage(self.cycle, self.candidate_path, self.guided)
        self.assertFalse(self.guided.exists())
        self.assertFalse((self.cycle / "coach/candidate.json").exists())

    def test_frozen_prompt_remains_bound_and_detects_tampering(self):
        from acv.player_adapter import PlayerAdapter
        adapter = PlayerAdapter()
        original = adapter.ac_prompt(self.cycle)
        with patch.object(campaign, "DEFAULT_PROMPT_ID", "a-later-default"), patch.object(
                campaign, "DEFAULT_PROMPT", self.tmp / "not-installed.md"):
            self.assertEqual(adapter.ac_prompt(self.cycle), original)
        (self.cycle / "coach/prompt.md").write_text("changed frozen prompt")
        with self.assertRaisesRegex(ValueError, "AC prompt changed"):
            adapter.ac_prompt(self.cycle)

    def test_old_or_changed_learning_protocol_is_not_resumed(self):
        protocol_path = self.cycle / "protocol.json"
        original = protocol_path.read_bytes()
        for value in (None, "old-first-seed-protocol"):
            with self.subTest(protocol=value):
                protocol = json.loads(original)
                if value is None:
                    protocol.pop("learning_protocol")
                else:
                    protocol["learning_protocol"] = value
                protocol_path.write_text(json.dumps(protocol))
                with self.assertRaisesRegex(ValueError, "incompatible Player learning protocol"):
                    campaign.contract(self.cycle)
        protocol_path.write_bytes(original)
        handoff_path = self.cycle / "baseline-handoff.json"
        handoff = read(handoff_path);handoff["learning_protocol"] = "different"
        handoff_path.write_text(json.dumps(handoff))
        with self.assertRaisesRegex(ValueError, "baseline handoff learning protocol"):
            campaign.contract(self.cycle)

    def test_guided_handoff_protocol_must_match(self):
        self.finish();campaign.stage(self.cycle, self.candidate_path, self.guided)
        path = self.cycle / "handoff.json"
        handoff = read(path);handoff["learning_protocol"] = "different"
        path.write_text(json.dumps(handoff))
        with self.assertRaisesRegex(ValueError, "guided handoff learning protocol"):
            campaign.report(self.cycle)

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
