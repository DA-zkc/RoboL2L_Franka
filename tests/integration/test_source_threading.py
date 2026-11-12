"""Explicit CPU-only native source-vs-serialized physics gate for Threading."""
import os
from pathlib import Path
import unittest


@unittest.skipUnless(os.environ.get('TG_THREADING_SOURCE_PARENT') and os.environ.get('TG_THREADING_EXPORTED_RECORDS'),'explicit native threading source and exported records required')
class SourceThreadingPhysicsTests(unittest.TestCase):
    def test_original_source_and_serialized_names_and_physics(self):
        import copy
        import hashlib
        import json
        import xml.etree.ElementTree as ET
        import mujoco
        import robosuite.models.objects as sdk
        from tests.integration.export_source_threading import load_threading_sources
        from runtime_plugins.tg_generated_env.procedural_asset import register_procedural_asset
        from task_generator.importers.native_check import FIELDS,compare_models
        before=dict(vars(sdk));classes=load_threading_sources(Path(os.environ.get('TG_THREADING_SOURCE_DIR','.superpowers/sdd/execution-plan/source-cache/threading')))
        parent=ET.parse(os.environ['TG_THREADING_SOURCE_PARENT']).getroot()
        records_path=Path(os.environ['TG_THREADING_EXPORTED_RECORDS']);records=json.loads(records_path.read_text())['assets']
        def compile_objects(objects):
            root=ET.Element('mujoco');root.append(copy.deepcopy(parent.find('compiler')))
            if parent.find('default') is not None:root.append(copy.deepcopy(parent.find('default')))
            asset=ET.SubElement(root,'asset');world=ET.SubElement(root,'worldbody')
            for obj in objects:
                for element in obj.asset:asset.append(copy.deepcopy(element))
                world.append(copy.deepcopy(obj.get_obj()))
            return mujoco.MjModel.from_xml_string(ET.tostring(root,encoding='unicode'))
        original=compile_objects([classes['needle'].NeedleObject(name='source_needle'),classes['ring_tripod'].RingTripodObject(name='source_ring')])
        objects=[]
        for label in ('needle','ring'):
            record=records['manifest:mimicgen/Threading/'+label]
            cls=register_procedural_asset(record['category'],record['procedural_xml']['path'],physical_geoms=record['native_binding']['geoms'])
            obj=cls(name='source_'+label);objects.append(obj)
            declared={element.get('name') for element in obj.get_obj().iter('geom')}
            self.assertTrue(set(obj.contact_geoms+obj.visual_geoms)<=declared)
        reloaded=compile_objects(objects)
        report=compare_models(original,reloaded,fields=FIELDS)
        report.update(scope='actual_original_threading_source_vs_serialized_reloaded_native_physics',mujoco_version=mujoco.__version__,candidate_records_sha256=hashlib.sha256(records_path.read_bytes()).hexdigest(),qualified=False,production_enabled=False)
        if os.environ.get('TG_THREADING_NATIVE_REPORT'):
            target=Path(os.environ['TG_THREADING_NATIVE_REPORT']);self.assertFalse(target.exists());target.write_text(json.dumps(report,indent=2)+'\n')
        self.assertEqual(set(before),set(vars(sdk)));self.assertTrue(all(vars(sdk)[key] is value for key,value in before.items()))
        self.assertEqual(report['status'],'pass',report)


if __name__=='__main__':unittest.main()
