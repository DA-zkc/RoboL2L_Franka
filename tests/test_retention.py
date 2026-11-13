"""Destructive-retention tests use only disposable synthetic temporary files."""
import copy
import hashlib
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from acv import retention
from acv.loop import BranchStore, load_ref, verify_manifest
from acv.outer import MetaLoop
from tests import test_agent_verifier_loop as agent_fixtures
from tests.test_agent_verifier_loop import review_response
from tests.test_branch_loop import FakePlayer


class MediaPlayer(FakePlayer):
    def _result(self, cycle, role, value):
        if role == "guided":
            role += "-" + Path(cycle).parent.name
        result = super()._result(cycle, role, value)
        folder = Path(result["history"]["task_dir"])
        additions = {"frames/frame.jpg": b"large simulated jpeg",
                     "debug/trace.jsonl": b'{"steps":[1,2]}',
                     "code/v00.py": b"print('task program')",
                     "scene/config.json": b'{"seed":51}',
                     "inputs/required.jpg": b"runtime input, not expendable media"}
        for name, data in additions.items():
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            if not p.exists():
                p.write_bytes(data)
        result["history"]["files"] = {
            p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in folder.rglob("*") if p.is_file()}
        result["history"]["history_policy"] = "full-task-v1"
        return result


class RetentionTests(unittest.TestCase):
    response = agent_fixtures.AgentVerifierLoopTests.response
    submit = agent_fixtures.AgentVerifierLoopTests.submit
    prepare_review = agent_fixtures.AgentVerifierLoopTests.prepare_review
    measure = staticmethod(agent_fixtures.AgentVerifierLoopTests.measure)

    def setUp(self):
        agent_fixtures.AgentVerifierLoopTests.setUp(self)
        self.player = MediaPlayer()
        self.store = BranchStore(self.root / "media-store", player=self.player)
        self.store.start("b1", self.family, self.ctx, "test-model", "high")

    def finish(self, decision="ACCEPT"):
        state, request = self.prepare_review()
        return self.store.submit_verdict("b1", review_response(request, decision))

    def test_full_then_compact_keeps_program_config_and_input_media(self):
        state, request = self.prepare_review()
        ref = state["rounds"][0]["guided"]
        before = load_ref(ref)
        frame = Path(before["files"]["frames/frame.jpg"]["path"])
        source = Path(before["original_task_dir"]) / "frames/frame.jpg"
        self.assertTrue(frame.exists())
        original_bytes = Path(ref["path"]).read_bytes()
        metrics = Path(state["rounds"][0]["v_metrics"]["path"]).read_bytes()
        self.store.submit_verdict("b1", review_response(request))
        after = verify_manifest(ref)
        self.assertFalse(frame.exists())
        self.assertFalse(source.exists())
        self.assertTrue(after["retention"]["complete"])
        self.assertFalse(after["retention"]["raw_evidence_complete"])
        for name in ("code/v00.py", "scene/config.json", "inputs/required.jpg"):
            self.assertIn(name, after["files"])
        self.assertIn("frames/frame.jpg", after["omitted_files"])
        self.assertEqual(Path(ref["path"]).read_bytes(), original_bytes)
        self.assertEqual(Path(state["rounds"][0]["v_metrics"]["path"]).read_bytes(), metrics)
        self.assertEqual(self.store.evidence("b1", 1, "guided", "frames/frame.jpg")["status"], "pruned")
        self.assertEqual(self.store.evidence("b1", 1, "guided", "code/v00.py")["status"], "available")
        self.assertEqual(self.store.status("b1")["phase"], "accepted")
        self.assertEqual(len(self.store.library()), 1)
        from acv.campaign import report, index
        cycle = self.store._folder("b1", 1) / "cycle"
        self.assertTrue(report(cycle)["complete"])
        self.assertTrue(index(cycle)["retention"]["complete"])
        exported = self.store.export("b1", self.root / "exported")
        self.assertEqual(exported["phase"], "accepted")
        coach = MetaLoop(self.store.root, player=self.player).coach_ready("b1")
        self.assertEqual(coach["phase"], "tg_pending")
        req = load_ref(coach["coach_request"])
        view = req["ac_library"]["b1"]["archive_views"][0]["guided"]
        self.assertIn("frames/frame.jpg", load_ref(view)["omitted_files"])

    def test_fixed_intermediate_accept_keeps_all_then_final_prunes_all_rounds(self):
        self.store = BranchStore(self.root / "fixed-store", player=self.player)
        self.store.start("b1", self.family, self.ctx, "test-model", "high", fixed_rounds=2)
        state, req = self.prepare_review()
        state = self.store.submit_verdict("b1", review_response(req))
        self.assertEqual(state["phase"], "ac")
        self.assertNotIn("retention", state)
        self.assertIn("frames/frame.jpg", load_ref(state["rounds"][0]["guided"])["files"])
        state, req = self.prepare_review()
        answer = review_response(req, "ADJUST")
        answer.update(best_round=1, selection_reason="Earlier accepted fixture")
        done = self.store.submit_verdict("b1", answer)
        self.assertEqual(done["best_round"], 1)
        for row in done["rounds"]:
            self.assertIn("frames/frame.jpg", load_ref(row["guided"])["omitted_files"])
        self.assertEqual(self.store.submit_verdict("b1", answer), done)

    def test_insufficient_and_adjust_do_not_delete(self):
        state, req = self.prepare_review()
        pending = self.store.submit_verdict("b1", review_response(req, "INSUFFICIENT"))
        self.assertNotIn("retention", pending)
        self.assertIn("frames/frame.jpg", load_ref(state["rounds"][0]["guided"])["files"])
        revised = self.store.submit_verdict("b1", review_response(req, "ADJUST"))
        self.assertNotIn("retention", revised)
        with self.assertRaisesRegex(ValueError, "completed"):
            self.store.compact("b1")

    def test_final_refused_compacts(self):
        self.store = BranchStore(self.root / "refused-store", player=self.player)
        self.store.start("b1", self.family, self.ctx, "test-model", "high", fixed_rounds=1)
        state, req = self.prepare_review()
        answer = review_response(req, "ADJUST")
        answer.update(best_round=None, selection_reason="None accepted")
        done = self.store.submit_verdict("b1", answer)
        self.assertEqual(done["phase"], "discarded")
        self.assertEqual(self.store.archive("b1")["mode"], retention.POLICY)
        self.assertEqual(self.store.library(), [])

    def test_kept_file_corruption_is_still_an_error(self):
        done = self.finish()
        kept = load_ref(done["rounds"][0]["guided"])["files"]["code/v00.py"]
        Path(kept["path"]).write_text("tampered")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            self.store.status("b1")

    def test_interrupted_delete_recovers_and_keeps_terminal_decision(self):
        state, req = self.prepare_review()
        original = Path.unlink
        interrupted = []
        def unlink(p, *args, **kwargs):
            if p.suffix == ".jpg" and not interrupted:
                interrupted.append(str(p))
                raise OSError("simulated interruption")
            return original(p, *args, **kwargs)
        with patch.object(Path, "unlink", unlink):
            with self.assertRaisesRegex(OSError, "simulated"):
                self.store.submit_verdict("b1", review_response(req))
        done = self.store.status("b1")
        self.assertEqual(done["phase"], "accepted")
        self.assertFalse(Path(interrupted[0]).exists())
        self.assertEqual(len(self.store.library()), 1)

    def test_changed_source_and_symlink_never_deleted(self):
        state, req = self.prepare_review()
        manifest = load_ref(state["rounds"][0]["guided"])
        source = Path(manifest["original_task_dir"]) / "frames/frame.jpg"
        source.write_bytes(b"new unsealed content")
        with self.assertRaisesRegex(ValueError, "source output changed"):
            self.store.submit_verdict("b1", review_response(req))
        self.assertEqual(source.read_bytes(), b"new unsealed content")
        outside = self.root / "outside.jpg"
        outside.write_bytes(b"not an experiment file")
        with self.assertRaises(ValueError):
            retention.safe_file(self.root, "../outside.jpg")
        link = self.root / "link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            retention.safe_file(self.root, "link/outside.jpg")
        self.assertEqual(outside.read_bytes(), b"not an experiment file")

    def test_input_manifest_and_code_literals_protect_media(self):
        folder = self.root / "inputs-test"
        folder.mkdir()
        contents = {"v00.py": b"open('frame.jpg')",
                    "frame.jpg": b"input", "other.jpg": b"also input",
                    "replay-inputs.json": b'{"files":["other.jpg"]}'}
        manifest = {"files": {}}
        for name, data in contents.items():
            p = folder / name
            p.write_bytes(data)
            manifest["files"][name] = {"path": str(p), "sha256": hashlib.sha256(data).hexdigest()}
        protected = retention.protected_inputs(manifest)
        self.assertIn("frame.jpg", protected)
        self.assertIn("other.jpg", protected)

    def test_dynamic_input_reads_keep_bulk_until_explicit_complete_declaration(self):
        folder = self.root / "dynamic"
        folder.mkdir()
        contents = {"v00.py": b"open(path_from_runtime)", "frame.jpg": b"input"}
        manifest = {"files": {}}
        for name, data in contents.items():
            p = folder / name
            p.write_bytes(data)
            manifest["files"][name] = {"path": str(p), "sha256": hashlib.sha256(data).hexdigest()}
        self.assertIn("frame.jpg", retention.protected_inputs(manifest))

    def test_completed_cleanup_does_not_delete_new_source_outputs(self):
        done = self.finish()
        original = load_ref(done["rounds"][0]["guided"])
        output = Path(original["original_task_dir"]) / "frames/frame.jpg"
        output.write_bytes(b"new output from a later manual replay")
        self.store.status("b1")
        self.assertTrue(output.exists())

    def test_tg_feedback_reads_compact_archive(self):
        self.finish()
        from task_proposer.evidence import read_loop_snapshot
        from tests.outer.test_contracts import fixture
        context = fixture("01-inputs.json")
        context["branches"] = {"b1": {"task_id": "retention-fixture", "family": "F03"}}
        snapshot = read_loop_snapshot(self.store, context)
        self.assertTrue(snapshot["feedback_summaries"]["task_results"][0]["admitted"])
        self.assertEqual(snapshot["task_history"]["active_branch_ids"], [])

    def test_compact_player_check_is_read_only_and_validates_retained_files(self):
        done = self.finish()
        manifest = load_ref(done["rounds"][0]["guided"])
        from types import SimpleNamespace
        from player.check import audit
        from player.journal import Ledger, LedgerError
        task_dir = Path(manifest["original_task_dir"])
        ctx = SimpleNamespace(task_dir=task_dir)
        self.assertEqual(audit(ctx, None, final=True), ([], []))
        ledger = Ledger(task_dir, self.ctx)
        with self.assertRaisesRegex(LedgerError, "read-only"):
            ledger.require_writable()

    def test_receipt_tamper_is_not_silently_complete(self):
        done = self.finish()
        Path(done["retention"]["plan"]["path"]).write_text("{}")
        with self.assertRaises(ValueError):
            self.store.status("b1")

    def test_other_branch_sharing_source_blocks_deletion(self):
        state, req = self.prepare_review()
        self.store.start("b2", self.family, self.ctx, "test-model", "high")
        with self.assertRaisesRegex(ValueError, "shared"):
            self.store.submit_verdict("b1", review_response(req))
        media = load_ref(state["rounds"][0]["guided"])["files"]["frames/frame.jpg"]
        self.assertTrue(Path(media["path"]).exists())

    def test_host_logs_and_analysis_scratch_retire_but_receipts_stay(self):
        state, req = self.prepare_review()
        host = self.store.root / "original-host-sessions/b1/round-01/ac"
        host.mkdir(parents=True)
        (host / "events.jsonl").write_text("full session")
        (host / "final.txt").write_text("final candidate")
        scratch = self.store._folder("b1", 1) / "verifier/scratch"
        scratch.mkdir(parents=True)
        (scratch / "large-analysis.bin").write_bytes(b"scratch")
        self.store.submit_verdict("b1", review_response(req))
        self.assertFalse((host / "events.jsonl").exists())
        self.assertTrue((host / "final.txt").exists())
        self.assertFalse((scratch / "large-analysis.bin").exists())

    def test_tampered_source_program_is_not_a_successful_compact_check(self):
        done = self.finish()
        manifest = load_ref(done["rounds"][0]["guided"])
        task_dir = Path(manifest["original_task_dir"])
        (task_dir / "code/v00.py").write_text("changed")
        from types import SimpleNamespace
        from player.check import audit
        problems, warnings = audit(SimpleNamespace(task_dir=task_dir), None)
        self.assertTrue(problems)

    def test_active_branch_cannot_use_a_forged_compact_marker(self):
        state, req = self.prepare_review()
        Path(state["rounds"][0]["guided"]["path"]).with_name("retention.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "active/full"):
            self.store.status("b1")

    def test_symlink_parent_root_is_not_a_deletion_boundary(self):
        parent = self.root / "outside"
        (parent / "child").mkdir(parents=True)
        link = self.root / "alias"
        link.symlink_to(parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            retention.safe_file(link / "child", "anything")
