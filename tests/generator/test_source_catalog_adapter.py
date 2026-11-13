import unittest
from pathlib import Path
import json

class SourceCatalogAdapterTests(unittest.TestCase):
    def test_actual_source_records_keep_all_entities_and_pending_status(self):
        from task_generator.source_catalog import annotate_source_record
        root=Path('.test-temp/remote-source-catalogs-v1/source-stove-mix-checker-v1')
        if not root.exists():self.skipTest('downloaded source record not available')
        native=json.loads((root/'catalog.json').read_text());config=json.loads((root/'config.json').read_text())
        result=annotate_source_record(native,config)
        self.assertEqual(len(result['native_catalog']['assets']),3)
        self.assertEqual(len(result['reference_config']['definition']['entities']),3)
        self.assertTrue(all(x.get('calibration_status')!='calibrated' for x in result['native_catalog']['profiles'].values()))
        self.assertFalse(result['catalog_projection']['diagnostics'],result['catalog_projection']['diagnostics'])
        self.assertEqual(len(result['catalog_projection']['catalog']['structures']),1)
    def test_aperture_matrix_projection_rebinds_native_public_and_config_profiles(self):
        from task_generator.source_catalog import project_insertion_relations
        from tests.generator.test_aperture_goals import ApertureGeometryTests
        p=ApertureGeometryTests().profile('F06');catalog={'profiles':{'old':p},'structures':{}}
        annotations={'profiles':{'old':{'native_kind':'profile','native_ref':'old','native_sha256':'oldhash','profile':{'id':'old','parameters':{}}}},'structures':{}}
        configs=[{'definition':{'goal':{'conditions':[{'predicate':'inserted','profile_ref':'old'}]}}}]
        native,semantic,updated=project_insertion_relations(catalog,annotations,configs)
        new=updated[0]['definition']['goal']['conditions'][0]['profile_ref']
        self.assertNotEqual(new,'old');self.assertEqual(native['profiles'][new]['aperture_relation'],'inserted_overlap')
        self.assertEqual(semantic['profiles'][new]['profile']['parameters']['min_insertion_depth_m'],.008)
        self.assertEqual(catalog['profiles']['old'],p)
