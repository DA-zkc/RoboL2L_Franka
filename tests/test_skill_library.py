"""Frozen experience is opt-in; guided sessions reuse inputs, never prior outputs."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from player import context, skill_library


class SkillLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="player-skills-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.aspire = self.tmp / "ASPIRE"
        script = self.aspire / ".claude/skills/iterative-debugging/scripts/campaign.py"
        script.parent.mkdir(parents=True)
        script.write_text(
            "def validate_skill_report(report, skills_dir=None, *, check_skill_files=True):\n"
            "    assert skills_dir is not None and not check_skill_files\n"
            "    return ['snippet rejected by upstream'] if report.get('bad_snippet') else []\n")
        self.old = script.parent.parent / "skills"
        self.old.mkdir()
        (self.old / "grasp.md").write_text("OLD_LEARNED_RIM_GRASP")
        self.ctx = self.make_context("baseline")

    def make_context(self, name, prior=None):
        root = self.tmp / name
        root.mkdir()
        (root / "campaign.json").write_text(json.dumps({"prior_skill_library": prior}))
        return context.build(aspire_root=self.aspire, run_root=root,
                             benchmark="libero-pro", suite="libero_10_swap", task_id=3)

    def report(self, ctx=None):
        ctx = ctx or self.ctx
        return {"schema_version": 1, **ctx.meta,
                "skill_library_sha": skill_library.load(ctx)["skill_library_sha"],
                "consulted": [], "proposed_edits": [], "proposed_new": []}

    def test_missing_configuration_means_empty_not_aspire_history(self):
        (self.ctx.run_root / "campaign.json").write_text("{}")
        manifest = skill_library.prepare(self.ctx)
        self.assertEqual(manifest["mode"], "empty")
        self.assertEqual(manifest["files"], {})
        self.assertEqual(manifest["skill_library_sha"], "e3b0c44298fc1c14")
        self.assertEqual(list(skill_library.snapshot_path(self.ctx).iterdir()), [])
        self.assertEqual((self.old / "grasp.md").read_text(), "OLD_LEARNED_RIM_GRASP")

    def test_explicit_source_is_copied_once_and_inherited_from_snapshot(self):
        ctx = self.make_context("explicit", str(self.old))
        frozen = skill_library.prepare(ctx)
        (self.old / "grasp.md").write_text("LATER_UNSELECTED_PROMOTION")
        self.assertEqual(skill_library.prepare(ctx), frozen)
        self.assertEqual((skill_library.snapshot_path(ctx) / "grasp.md").read_text(), "OLD_LEARNED_RIM_GRASP")
        guided = self.make_context("guided", str(self.old))
        self.assertEqual(skill_library.prepare(guided, inherit_from=ctx), frozen)
        self.assertEqual((skill_library.snapshot_path(guided) / "grasp.md").read_text(), "OLD_LEARNED_RIM_GRASP")

    def test_guided_stays_empty_despite_baseline_skill_proposals(self):
        skill_library.prepare(self.ctx)
        self.ctx.task_dir.mkdir(parents=True)
        (self.ctx.task_dir / "skill_report.json").write_text(json.dumps({"proposed_new": ["new finding"]}))
        guided = self.make_context("guided")
        skill_library.prepare(guided, inherit_from=self.ctx)
        self.assertEqual(skill_library.load(guided)["files"], {})

    def test_inherit_rejects_a_different_declared_source(self):
        skill_library.prepare(self.ctx)
        guided = self.make_context("guided", str(self.old))
        with self.assertRaisesRegex(ValueError, "differs from the frozen baseline"):
            skill_library.prepare(guided, inherit_from=self.ctx)
        self.assertFalse(skill_library.manifest_path(guided).exists())

    def test_snapshot_tampering_and_config_drift_are_rejected(self):
        skill_library.prepare(self.ctx)
        unwanted = skill_library.snapshot_path(self.ctx) / "leaked.md"
        unwanted.write_text("old strategy")
        with self.assertRaisesRegex(ValueError, "frozen skill library"):
            skill_library.load(self.ctx)
        unwanted.unlink()
        (self.ctx.run_root / "campaign.json").write_text(json.dumps({"prior_skill_library": str(self.old)}))
        with self.assertRaisesRegex(ValueError, "frozen skill library"):
            skill_library.require_writable(self.ctx)

    def test_empty_report_accepts_new_proposals_but_rejects_consulted_history(self):
        skill_library.prepare(self.ctx)
        report = self.report()
        report["proposed_new"] = [{"skill": "grasp.md", "title": "new evidence", "trigger": "observed slip",
                                   "code": "result = 1", "evidence": "this run's public observations"}]
        self.assertEqual(skill_library.report_problems(self.ctx, report), [])
        report["consulted"] = [{"skill": "grasp.md", "verdict": "useful", "evidence": "copied old code"}]
        self.assertTrue(any("absent from the frozen snapshot" in p
                            for p in skill_library.report_problems(self.ctx, report)))

    def test_report_hash_task_lists_and_paths_are_checked(self):
        skill_library.prepare(self.ctx)
        report = self.report()
        report.update(skill_library_sha="invented", task_id=4, proposed_edits="not a list")
        report["proposed_new"] = [{"skill": "../outside.md"}]
        problems = skill_library.report_problems(self.ctx, report)
        for expected in ("skill_library_sha", "task identity", "must be a list", "safe relative"):
            self.assertTrue(any(expected in p for p in problems), problems)

    def test_original_snippet_validation_is_retained(self):
        skill_library.prepare(self.ctx)
        report = self.report(); report["bad_snippet"] = True
        self.assertIn("snippet rejected by upstream", skill_library.report_problems(self.ctx, report))

    def test_validation_and_loading_are_read_only(self):
        skill_library.prepare(self.ctx)
        report = self.report()
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.tmp.rglob("*") if p.is_file()}
        self.assertEqual(skill_library.report_problems(self.ctx, report), [])
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns)
                                  for p in self.tmp.rglob("*") if p.is_file()})

    def test_old_records_and_old_staged_prompts_cannot_be_retrofitted(self):
        for name, artifact in (("old-ledger", "libero-pro/suite/task_1/player_events.jsonl"),
                               ("old-prompt", "player-prompts/worker.txt")):
            with self.subTest(artifact=artifact):
                ctx = self.make_context(name)
                path = ctx.run_root / artifact
                path.parent.mkdir(parents=True); path.write_text("old artifact")
                with self.assertRaisesRegex(ValueError, "historical Player runs"):
                    skill_library.require_writable(ctx)
                self.assertFalse(skill_library.manifest_path(ctx).exists())
                self.assertEqual(path.read_text(), "old artifact")

    def test_relative_or_implicit_alias_source_is_rejected(self):
        for value in ("skills", "", True, {}):
            with self.subTest(value=value):
                (self.ctx.run_root / "campaign.json").write_text(json.dumps({"prior_skill_library": value}))
                with self.assertRaisesRegex(ValueError, "explicit absolute"):
                    context.read_campaign(self.ctx.run_root)

    def test_snapshot_cannot_include_symlinks(self):
        skill_library.prepare(self.ctx)
        link = skill_library.snapshot_path(self.ctx) / "leak.md"
        try:
            link.symlink_to(self.old / "grasp.md")
        except OSError:
            self.skipTest("symlink creation requires platform privileges")
        with self.assertRaisesRegex(ValueError, "symlinks"):
            skill_library.load(self.ctx)


if __name__ == "__main__":
    unittest.main()
