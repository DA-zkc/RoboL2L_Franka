"""Complete media archives remain immutable and do not load videos into memory."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from acv.evidence import FULL_TASK
from acv.loop import archive_player, verify_manifest


class EvidenceArchiveTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "player"
        self.source.mkdir()
        self.data = b"frame-data\x00\xff" * 200000
        (self.source / "motion.mp4").write_bytes(self.data)
        self.result = {"history": {
            "task": {"task_id": 1}, "task_dir": str(self.source),
            "files": {"motion.mp4": hashlib.sha256(self.data).hexdigest()},
            "ledger_head": "fixture", "summary": {}, "history_policy": FULL_TASK,
        }, "metrics": {}}
        self.destination = self.root / "archive"

    def test_archive_retry_and_verification_stream_media_and_survive_source_removal(self):
        original = Path.read_bytes

        def read_bytes(path):
            if path.suffix == ".mp4":
                raise AssertionError("must stream large media")
            return original(path)

        with patch.object(Path, "read_bytes", read_bytes):
            ref = archive_player(self.destination, self.result)
            self.assertEqual(archive_player(self.destination, self.result), ref)
            manifest = verify_manifest(ref)
            (self.source / "motion.mp4").unlink()
            self.assertEqual(verify_manifest(ref), manifest)
        self.assertEqual((self.destination / "files/motion.mp4").read_bytes(), self.data)

    def test_changed_source_does_not_seal_a_partial_file(self):
        (self.source / "motion.mp4").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed while archiving"):
            archive_player(self.destination, self.result)
        self.assertFalse((self.destination / "manifest.json").exists())
        self.assertEqual(list((self.destination / "files").iterdir()), [])
        (self.source / "motion.mp4").write_bytes(self.data)
        verify_manifest(archive_player(self.destination, self.result))

    def test_added_source_file_invalidates_full_manifest_before_copy(self):
        (self.source / "late.txt").write_text("late evidence")
        with self.assertRaisesRegex(ValueError, "file set changed"):
            archive_player(self.destination, self.result)
        self.assertFalse(self.destination.exists())

    def test_added_archived_file_and_changed_media_are_detected(self):
        ref = archive_player(self.destination, self.result)
        extra = self.destination / "files/late.txt"
        extra.write_text("unsealed")
        with self.assertRaisesRegex(ValueError, "file set changed"):
            verify_manifest(ref)
        extra.unlink()
        media = self.destination / "files/motion.mp4"
        media.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            verify_manifest(ref)
        with self.assertRaisesRegex(ValueError, "immutable artifact changed"):
            archive_player(self.destination, self.result)
        self.assertEqual(media.read_bytes(), b"changed")
