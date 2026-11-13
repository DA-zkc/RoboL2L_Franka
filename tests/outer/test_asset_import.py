import hashlib
import tempfile
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from task_generator.importers.mjcf import import_asset

class AssetImportTest(unittest.TestCase):
    def test_copy_namespace_and_dependencies_without_physics_edits(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';source.mkdir();(source/'mesh').mkdir()
            mesh=source/'mesh'/'shape.obj';mesh.write_text('v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n')
            xml=source/'object.xml'
            xml.write_text('<mujoco><compiler meshdir="mesh"/><asset><mesh name="shape" file="shape.obj"/></asset><worldbody><body name="root"><geom name="collision" type="mesh" mesh="shape" mass="0.12" friction="1 0.005 0.0001"/></body></worldbody></mujoco>')
            original=xml.read_bytes()
            report=import_asset(xml,root/'out',asset_ref='asset:test@v1',source_root=source,source_commit='fixture',license_ref='fixture-license',scale_to_m=1)
            self.assertEqual(xml.read_bytes(),original)
            self.assertEqual(report['status'],'candidate_only')
            tree=ET.parse(report['model_path'])
            geom=tree.find('.//geom');self.assertEqual(geom.attrib['mass'],'0.12')
            self.assertEqual(geom.attrib['friction'],'1 0.005 0.0001')
            self.assertNotEqual(geom.attrib['name'],'collision')
            copied=Path(report['model_path']).parent/tree.find('.//mesh').attrib['file']
            self.assertEqual(copied.read_bytes(),mesh.read_bytes())

    def test_missing_or_escaping_dependency_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';source.mkdir();(root/'outside.obj').write_text('v 0 0 0')
            xml=source/'asset.xml';xml.write_text('<mujoco><asset><mesh name="x" file="../outside.obj"/></asset></mujoco>')
            with self.assertRaises(ValueError):
                import_asset(xml,root/'out',asset_ref='test',source_root=source,source_commit='fixture',license_ref='fixture',scale_to_m=1)

    def test_unknown_units_and_negative_mass_do_not_become_ready(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);xml=root/'asset.xml';xml.write_text('<mujoco><worldbody><body name="x"><inertial mass="-1" diaginertia="1 1 1"/></body></worldbody></mujoco>')
            for units in (None,True,1):
                with self.assertRaises(ValueError):
                    import_asset(xml,root/'out',asset_ref='test',source_root=root,source_commit='fixture',license_ref='fixture',scale_to_m=units)

    def test_identical_includes_stay_distinct_input_files(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source';src.mkdir()
            for name,content in [('a','first'),('b','second')]:
                folder=src/name;folder.mkdir()
                (folder/'piece.xml').write_text('<mujoco><worldbody><body><geom type="sphere" size="0.01"/></body></worldbody></mujoco>')
            main=src/'main.xml';main.write_text('<mujoco><include file="a/piece.xml"/><include file="b/piece.xml"/></mujoco>')
            report=import_asset(main,root/'out',asset_ref='test',source_root=src,source_commit='fixture',license_ref='fixture',scale_to_m=1)
            includes=ET.parse(report['model_path']).findall('include')
            self.assertNotEqual(includes[0].get('file'),includes[1].get('file'))

    def test_included_assets_use_pinned_main_xml_meshdir(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source';(src/'mesh').mkdir(parents=True);(src/'nested').mkdir()
            (src/'mesh'/'part.obj').write_text('fixture mesh bytes')
            (src/'nested'/'part.xml').write_text('<mujoco><asset><mesh name="part" file="part.obj"/></asset></mujoco>')
            main=src/'main.xml';main.write_text('<mujoco><compiler meshdir="mesh"/><include file="nested/part.xml"/></mujoco>')
            report=import_asset(main,root/'out',asset_ref='test',source_root=src,source_commit='fixture',license_ref='fixture',scale_to_m=1)
            self.assertEqual(len(report['source_hashes']),3)
