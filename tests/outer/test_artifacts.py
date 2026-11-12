import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from task_proposer.artifacts import read_ref, seal


class ArtifactTest(unittest.TestCase):
    def test_failed_write_is_not_published_as_an_immutable_artifact(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);name=hashlib.sha256(b'hello').hexdigest()+'.txt'
            with patch('os.fsync',side_effect=OSError('disk failure')):
                with self.assertRaises(OSError):seal(root,'hello',suffix='.txt')
            self.assertFalse((root/name).exists())
            ref=seal(root,'hello',suffix='.txt');self.assertEqual(read_ref(ref,root,json_value=False),b'hello')

    def test_hash_tampering_escape_and_conflicting_symlink_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'artifacts';ref=seal(root,{'x':1})
            with self.assertRaisesRegex(ValueError,'escapes'):read_ref(ref,root/'other')
            path=Path(ref['path']);path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash'):read_ref(ref,root)
            path.unlink();other=Path(d)/'outside';other.write_text('{"x":1}');path.symlink_to(other)
            with self.assertRaises(ValueError):seal(root,{'x':1})
