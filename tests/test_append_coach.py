import copy
import unittest
from unittest.mock import patch
from acv.loop import load_ref
from acv.outer import MetaLoop
from tests import test_branch_loop as fixtures


class AppendCoachTests(unittest.TestCase):
    def setUp(self):
        from tests.family_helpers import family
        self.original_goal = '拿起一个黄色杯子。\nKeep the handle facing left; do not move the blue bowl.  '
        with patch.object(fixtures, "family", side_effect=lambda root: family(root, goal=self.original_goal)):
            fixtures.BranchLoopTests.setUp(self)
    response = fixtures.BranchLoopTests.response
    submit = fixtures.BranchLoopTests.submit

    def accept(self):
        self.submit()
        self.player.guided_results[str(self.store._folder("b1", 1) / "cycle")] = fixtures.result(2)
        return self.store.verify("b1")

    def test_admission_publishes_once_and_tg_can_read(self):
        state = self.accept()
        outer = MetaLoop(self.store.root, player=self.player)
        job = outer.status("b1")
        self.assertEqual(job["phase"], "tg_pending")
        meta = load_ref(job["meta"])
        self.assertEqual(meta["coach_mode"], "append-v1")
        self.assertEqual(meta["source_entry_ids"], ["b1"])
        text = meta["documents"]["append-coach.md"]
        original_goal = load_ref(load_ref(state["admission"])["family_ref"])["goal"]
        self.assertEqual(original_goal, self.original_goal)
        self.assertIn("### Original task goal\n\n" + original_goal + "\n\nSource task:", text)
        self.assertLess(text.index("### Original task goal"), text.index("### Strategic"))
        for value in load_ref(state["admission"])["guidance"].values():
            self.assertIn(value, text)
        self.assertIn(load_ref(state["admission"])["candidate"]["sha256"], text)
        self.store.verify("b1")
        self.assertEqual(outer.status("b1")["meta"], job["meta"])
        self.assertEqual(outer.tg_index("b1")["meta_documents"], ["append-coach.md"])
        catalog = [{"id": "source-1", "original_goal": self.family["goal"]}]
        ready = outer.tg_ready("b1", catalog, ["append-coach.md"])
        self.assertIn("append-coach.md", load_ref(ready["snapshot"])["meta_documents"])

    def test_second_admission_preserves_old_meta_even_while_tg_pending(self):
        with patch("acv.loop.BranchStore._auto_coach"):
            self.accept()
        outer = MetaLoop(self.store.root, player=self.player)
        pending = outer.coach_ready("b1")
        outer.submit_coach("b1", {
            "request_id": load_ref(pending["coach_request"])["request_id"],
            "documents": {"append-coach.md": "# Existing notes\nKeep exactly.",
                          "other.md": "Unrelated manual document"},
            "source_entry_ids": ["b1"], "change_summary": "Existing curated Meta",
            "unresolved_conflicts": ["Existing conflict stays unresolved"]})
        first_ref = outer.status("b1")["meta"]
        first = load_ref(first_ref)
        ctx = dict(self.ctx, run_root=str(self.root / "baseline-2"))
        self.store.start("b2", self.family, ctx, "test-model", "high", verifier_version="naive-v1")
        state = self.store.baseline_ready("b2")
        request = load_ref(state["rounds"][0]["ac_request"])
        candidate = copy.deepcopy(load_ref(self.store.status("b1")["admission"])["guidance"])
        response = {"request_id": request["request_id"], "candidate": {
            "guidance": candidate, "reconstruction": "fixture", "diagnosis": "fixture",
            "audit": "fixture", "predictions": [
                {"trigger": "entry", "behavior": "observe", "evidence": "receipt"}]*2}}
        self.store.submit_ac("b2", response, self.root / "guided-b2")
        self.player.guided_results[str(self.store._folder("b2", 1) / "cycle")] = fixtures.result(1)
        self.store.verify("b2")
        second = load_ref(outer.status("b2")["meta"])
        self.assertEqual((second["version"], second["parent_version"]), (2, 1))
        self.assertEqual(second["source_entry_ids"], ["b1", "b2"])
        self.assertTrue(second["documents"]["append-coach.md"].startswith(first["documents"]["append-coach.md"]))
        self.assertEqual(load_ref(first_ref), first)
        self.assertEqual(second["documents"]["other.md"], first["documents"]["other.md"])
        self.assertEqual(second["unresolved_conflicts"], first["unresolved_conflicts"])

    def test_publish_failure_rolls_back_admission_and_retry_succeeds(self):
        self.submit()
        self.player.guided_results[str(self.store._folder("b1", 1) / "cycle")] = fixtures.result(2)
        with patch("acv.outer.MetaLoop._submit_coach", side_effect=ValueError("publish failed")):
            with self.assertRaisesRegex(ValueError, "publish failed"):
                self.store.verify("b1")
        with self.store.transaction() as db:
            for table in ("admissions", "meta_jobs", "meta_revisions"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + table).fetchone()[0], 0)
        self.assertEqual(self.store.verify("b1")["phase"], "accepted")
        self.assertEqual(MetaLoop(self.store.root).status("b1")["phase"], "tg_pending")


    def test_adjust_does_not_publish_meta(self):
        self.submit()
        self.assertEqual(self.store.verify("b1")["phase"], "ac")
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM meta_revisions").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM meta_jobs").fetchone()[0], 0)
