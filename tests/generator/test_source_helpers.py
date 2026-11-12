import re
import unittest


class SourceCategoryTests(unittest.TestCase):
    def test_threading_source_bytes_match_git_blob_without_added_newline(self):
        import tempfile
        from pathlib import Path
        from tests.integration.export_source_threading import verify_threading_sources
        root=Path('.superpowers/sdd/execution-plan/source-cache/threading')
        sources=verify_threading_sources(root)
        self.assertEqual(set(sources),{'needle.py','ring_tripod.py'})
        self.assertTrue(all(not raw.endswith(b'\n') for raw in sources.values()))
        with tempfile.TemporaryDirectory() as tmp:
            for name,raw in sources.items():(Path(tmp)/name).write_bytes(raw)
            (Path(tmp)/'needle.py').write_bytes(sources['needle.py']+b'\n')
            with self.assertRaisesRegex(ValueError,'source hash'):verify_threading_sources(tmp)

    def test_source_subtree_sites_are_kept_when_sdk_inventory_is_empty(self):
        import xml.etree.ElementTree as ET
        from types import SimpleNamespace
        from tests.integration.inspect_native_candidates import native_source_sites
        tree=ET.fromstring('<body><body><site name="native_probe_cook_region"/></body></body>')
        obj=SimpleNamespace(sites=[],get_obj=lambda:tree)
        self.assertEqual(native_source_sites(obj),['native_probe_cook_region'])

    def test_material_source_locals_are_resolved_in_original_statement_order(self):
        from tests.integration.export_source_lever import source_materials
        raw='class Kitchen:\n def _load_model(self):\n  tex_attrib={"type":"cube"}\n  mat_attrib={"shininess":"0.1"}\n  darkwood=CustomMaterial(tex_attrib=tex_attrib)\n  metal=CustomMaterial(mat_attrib=mat_attrib)\n  mat_attrib={"shininess":"0.2"}\n  redwood=CustomMaterial(mat_attrib=mat_attrib)\n'
        values=source_materials(raw,lambda **kwargs:kwargs)
        self.assertEqual(values['metal']['mat_attrib'],{'shininess':'0.1'})
        self.assertEqual(values['redwood']['mat_attrib'],{'shininess':'0.2'})

    def test_nut_peg_category_keeps_source_identifier_separate(self):
        from tests.integration.export_source_nutassembly import source_category
        for label in ('square','round','peg1','peg2'):
            category=source_category(label,'0123456789ab'+'0'*52)
            self.assertRegex(category,r'^tg_[a-z]+(?:_[a-z]+)*$')
        self.assertIn('peg_one',source_category('peg1','0'*64))
        self.assertIn('peg_two',source_category('peg2','0'*64))
        with self.assertRaises(ValueError):source_category('peg3','0'*64)
