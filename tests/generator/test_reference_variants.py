import json
from pathlib import Path
import tempfile
import unittest
from task_generator.reference_variants import write_reference_matrix
from task_generator.catalog_projection import project_catalog, project_generator_inputs
from task_generator.config import resolve_bindings

ROOT=Path(__file__).resolve().parents[2]

class CommonReferenceMatrixTests(unittest.TestCase):
    def test_composed_world_goal_follows_scene_translation_without_moving_local_geometry(self):
        from task_generator.reference_variants import translate_world_profile
        source = dict(region_xy_lower_m=[.08, -.06], region_xy_upper_m=[.2, .06],
                      support_height_m=.9, aperture_center_m=[0, 0, .01],
                      public_region=dict(source_xy_lower_m=[.08, -.06],
                                         translation_m=[.1, .2, 0], support_height_m=.9),
                      region_provenance=dict(workspace_translation_m=[.1, .2, 0]))
        moved = translate_world_profile(source, [.3, -.2, .05])
        self.assertEqual(source['region_xy_lower_m'], [.08, -.06])
        for got, want in zip(moved['region_xy_lower_m'], [.38, -.26]):
            self.assertAlmostEqual(got, want)
        self.assertEqual(moved['aperture_center_m'], source['aperture_center_m'])
        self.assertEqual(moved['public_region']['source_xy_lower_m'], [.08, -.06])
        self.assertEqual(moved['public_region']['translation_m'], [.4, 0, .05])
        self.assertEqual(moved['region_provenance']['workspace_translation_m'], [.4, 0, .05])
        self.assertAlmostEqual(moved['support_height_m'], .95)
        self.assertAlmostEqual(moved['public_region']['support_height_m'], .95)

    def test_public_profile_parameters_follow_native_world_translation(self):
        from task_generator.reference_variants import compose_reference_configs
        with tempfile.TemporaryDirectory() as tmp:
            matrix=write_reference_matrix(ROOT,tmp)
            read=lambda ref:json.loads(Path(ref['path']).read_text())
            native=read(matrix['native_catalog_ref']);annotations=read(matrix['annotations_ref'])
            row=next(r for r in matrix['cases'] if r['family']=='F05' and r['variation']['kind']=='source')
            config=read(row['config_ref']);pid=config['definition']['goal']['conditions'][0]['profile_ref']
            annotations['profiles'][pid]['profile']['parameters']={k:native['profiles'][pid][k] for k in ('region_xy_lower_m','region_xy_upper_m')}
            result=compose_reference_configs([config],native,annotations,task_id='translated-public-region',translations=[[.1,.2,0]])
            moved=result['config']['definition']['goal']['conditions'][0]['profile_ref']
            for key in ('region_xy_lower_m','region_xy_upper_m'):
                self.assertEqual(result['annotations']['profiles'][moved]['profile']['parameters'][key],result['native_catalog']['profiles'][moved][key])

    def test_actual_sources_and_compositions_preserve_bindings_and_pending_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            matrix=write_reference_matrix(ROOT,tmp)
            read=lambda ref:json.loads(Path(ref['path']).read_text())
            native=read(matrix['native_catalog_ref']);annotations=read(matrix['annotations_ref'])
            self.assertEqual(len(matrix['cases']),26)
            self.assertEqual(len({r['family'] for r in matrix['cases']}),13)
            self.assertEqual(project_catalog(native,annotations)['diagnostics'],[])
            for row in matrix['cases']:
                config=read(row['config_ref']);resolve_bindings(config,native,mode='calibration')
                projection=project_generator_inputs(config['definition'],native,annotations)
                self.assertEqual(projection['diagnostics'],[])
                self.assertEqual(projection['diagnostics'],[])
                if row['variation']['kind']=='composition':
                    task=config['definition']
                    self.assertEqual({e['id'] for e in task['entities']},{p['entity'] for p in config['initialization_parameters']})
                    self.assertEqual({c['id'] for c in task['goal']['conditions']},{cid for s in task['composition']['stages'] for cid in s['condition_ids']})
                    for ref in task['references']:
                        self.assertFalse(native['structures'][ref['structure_id']]['enabled'])
                    if row['family']=='F05':
                        regions=[native['profiles'][c['profile_ref']] for c in task['goal']['conditions']]
                        self.assertAlmostEqual(regions[1]['region_xy_lower_m'][1]-regions[0]['region_xy_lower_m'][1],.4)
                        self.assertAlmostEqual(regions[1]['region_xy_upper_m'][1]-regions[0]['region_xy_upper_m'][1],.4)
                    if row['family']=='Mix':
                        self.assertTrue(any('frypan' in e['id'] for e in task['entities']))
                        self.assertIn('F01',{s['family'] for s in task['composition']['stages']})
