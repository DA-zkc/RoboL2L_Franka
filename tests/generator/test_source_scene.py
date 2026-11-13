import unittest
from task_generator.source_scene import parse_source_scene
class SourceSceneTests(unittest.TestCase):
    def test_native_sampler_quaternion_is_not_reinterpreted_as_factory_axis(self):
        import math
        from task_generator.source_scene import native_quaternion_rpy
        actual=native_quaternion_rpy([math.sqrt(.5),0,0,math.sqrt(.5)])
        for a,b in zip(actual,[0,0,math.pi/2]):self.assertAlmostEqual(a,b)

    def test_fixture_region_yaw_is_retained(self):
        text='(define (problem room) (:fixtures cabinet - cabinet) (:regions (r (:target table) (:ranges ((0 0 1 1))) (:yaw_rotation ((.2 .4))))) (:init (On cabinet table_r)) (:goal (And)))'
        self.assertEqual(parse_source_scene(text,'source:scene')['regions'][0]['yaw_rotation'],[.2,.4])

    def test_backgrounds_are_not_filtered_by_interest_or_goal(self):
        text='(define (problem room) (:fixtures floor - floor) (:objects a b - can tray - tray) (:obj_of_interest a tray) (:regions (r (:target floor) (:ranges ((-.1 -.2 .1 .2))))) (:init (On a floor_r) (On b floor_r)) (:goal (And (In a tray))))'
        result=parse_source_scene(text,'source:scene')
        self.assertEqual([r['name'] for r in result['instances']],['floor','a','b','tray'])
        self.assertEqual(result['regions'][0]['ranges'],[[-.1,-.2,.1,.2]])
        self.assertEqual(len(result['initial_relations']),2)
    def test_actual_libero_background_import_preserves_all_seven_objects(self):
        # Pose placeholders exercise only inventory/projection; native sampler
        # equivalence is checked separately on the installed benchmark.
        import json
        from pathlib import Path
        from task_generator.source_scene import import_scene_backgrounds
        from task_generator.catalog_projection import project_generator_inputs,project_catalog
        root=Path(__file__).resolve().parents[2]
        read=lambda p:json.loads((root/p).read_text())
        inventory=read('catalogs/source-scenes-v1/inventory.json')
        result=import_scene_backgrounds(read('catalogs/unified/native-catalog-v1.json'),read('catalogs/unified/annotations-v1.json'),read('catalogs/unified/reference-configs/F03.json'),inventory['scenes']['F03'],inventory['assets'],core_instances={'alphabet_soup_1':'object','basket_1':'container'},workspace_translation_m=[0,0,.9],source_poses={r['name']:dict(rpy_rad=[0,0,0]) for r in inventory['scenes']['F03']['instances']})
        self.assertEqual(len(result['config']['definition']['entities']),7)
        self.assertEqual(set(result['instance_bindings']),{r['name'] for r in inventory['scenes']['F03']['instances'] if r['kind']=='object'})
        self.assertEqual(project_catalog(result['native_catalog'],result['annotations'])['diagnostics'],[])
        diagnostics=project_generator_inputs(result['config']['definition'],result['native_catalog'],result['annotations'])['diagnostics']
        self.assertEqual({d['code'] for d in diagnostics},set())
    def test_actual_tabletop_scene_includes_articulated_background_fixtures(self):
        import json
        from pathlib import Path
        from task_generator.source_scene import import_scene_backgrounds
        from task_generator.catalog_projection import project_catalog,project_generator_inputs
        root=Path(__file__).resolve().parents[2];read=lambda p:json.loads((root/p).read_text())
        inventory=read('catalogs/source-scenes-v2/inventory.json')
        result=import_scene_backgrounds(read('catalogs/unified/native-catalog-v1.json'),read('catalogs/unified/annotations-v1.json'),read('catalogs/unified/reference-configs/F02.json'),inventory['scenes']['F02'],inventory['assets'],core_instances={'akita_black_bowl_1':'object','plate_1':'support'},workspace_translation_m=[0,0,.9],source_poses={r['name']:dict(rpy_rad=[0,0,0]) for r in inventory['scenes']['F02']['instances']})
        self.assertEqual(len(result['config']['definition']['entities']),7)
        fixtures=[a for mid,a in result['native_catalog']['assets'].items() if mid.startswith('manifest:source_scene/') and a.get('category')=='wooden_cabinet']
        self.assertEqual(len(fixtures[0]['scalar_joints']),3)
        self.assertTrue(all('mechanism' not in j for j in fixtures[0]['scalar_joints']))
        self.assertEqual(project_catalog(result['native_catalog'],result['annotations'])['diagnostics'],[])
        self.assertEqual({d['code'] for d in project_generator_inputs(result['config']['definition'],result['native_catalog'],result['annotations'])['diagnostics']},set())
