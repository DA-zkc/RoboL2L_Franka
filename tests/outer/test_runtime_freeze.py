from pathlib import Path
import tempfile
import unittest
from runtime_plugins.freeze_code import freeze_code,verify_code


class RuntimeFreezeTest(unittest.TestCase):
    def source(self,root):
        for package in ('task_proposer','task_generator','runtime_plugins'):
            p=root/package;p.mkdir(parents=True);(p/'__init__.py').write_text('VERSION = "frozen"\n')
        (root/'task_proposer/prompts').mkdir();(root/'task_proposer/prompts/propose.md').write_text('frozen prompt')
        (root/'private.env').write_text('THIS_MUST_NOT_BE_COPIED')

    def test_frozen_code_survives_source_changes_and_is_content_addressed(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source';self.source(source)
            a=freeze_code(source,Path(d)/'cache');b=freeze_code(source,Path(d)/'cache')
            self.assertEqual(a,b);self.assertNotIn('private.env',a['files'])
            (source/'task_generator/__init__.py').write_text('VERSION = "new source"\n')
            verify_code(a['root'])
            self.assertIn('frozen',(Path(a['root'])/'task_generator/__init__.py').read_text())
            c=freeze_code(source,Path(d)/'cache');self.assertNotEqual(a['code_sha256'],c['code_sha256'])

    def test_tampered_snapshot_or_extra_source_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source';self.source(source);a=freeze_code(source,Path(d)/'cache')
            copied=Path(a['root'])/'task_generator/__init__.py';copied.write_text('changed')
            with self.assertRaisesRegex(ValueError,'hash'):verify_code(a['root'])
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source';self.source(source);a=freeze_code(source,Path(d)/'cache')
            (Path(a['root'])/'task_generator/injected.py').write_text('code')
            with self.assertRaisesRegex(ValueError,'closure'):verify_code(a['root'])

    def test_package_dependency_symlink_is_not_silently_frozen_from_another_tree(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source';self.source(source);outside=Path(d)/'other.py';outside.write_text('outside')
            (source/'task_generator/other.py').symlink_to(outside)
            with self.assertRaises(ValueError):freeze_code(source,Path(d)/'cache')
