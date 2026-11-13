import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
import xml.etree.ElementTree as ET
from runtime_plugins.tg_generated_env.native_export import export_native_model

class NativeDependencyResolutionTests(unittest.TestCase):
    def test_include_does_not_use_texture_directory_and_inherits_main_mesh_directory(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'parts').mkdir();(root/'mesh').mkdir();(root/'texture').mkdir()
            (root/'mesh/shape.stl').write_bytes(b'actual mesh');(root/'texture/image.png').write_bytes(b'actual image')
            (root/'parts/model.xml').write_text('<mujocoinclude><compiler angle="radian"/><asset><mesh name="shape" file="shape.stl"/><texture name="t" type="2d" file="image.png"/></asset></mujocoinclude>')
            raw='<mujoco><compiler meshdir="mesh" texturedir="texture"/><include file="parts/model.xml"/><worldbody/></mujoco>'
            mapping=[];refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw)),root/'out',[root],source_base=root,dependency_mapping=mapping)
            self.assertEqual(len(refs),4)
            self.assertEqual({Path(row['source']['path']).name for row in mapping},{'model.xml','shape.stl','image.png'})
            self.assertEqual({Path(r['path']).read_bytes() for r in refs if not r['path'].endswith('.xml')},{b'actual mesh',b'actual image'})
            for ref in refs:
                if not ref['path'].endswith('.xml'):continue
                tree=ET.parse(ref['path'])
                for compiler in tree.iter('compiler'):
                    self.assertNotIn('meshdir',compiler.attrib);self.assertNotIn('texturedir',compiler.attrib)
    def test_nested_include_uses_main_first_then_current_file_fallback(self):
        from runtime_plugins.tg_generated_env.native_file_dependencies import NativeFileDependencies
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'parts').mkdir();(root/'shared.xml').write_text('<mujocoinclude><body name="main_selected"/></mujocoinclude>')
            (root/'parts/shared.xml').write_text('<mujocoinclude><body name="wrong_shadow"/></mujocoinclude>')
            (root/'parts/local.xml').write_text('<mujocoinclude><body name="fallback_selected"/></mujocoinclude>')
            (root/'parts/outer.xml').write_text('<mujocoinclude><include file="shared.xml"/><include file="local.xml"/></mujocoinclude>')
            deps=NativeFileDependencies(ET.fromstring('<mujoco><worldbody><include file="parts/outer.xml"/></worldbody></mujoco>'),root,[root],include_assets=False)
            expanded=deps.expanded_root();self.assertEqual([b.get('name') for b in expanded.iter('body')],['main_selected','fallback_selected'])
    def test_assetdir_order_and_repeated_include_follow_effective_compiler_state(self):
        from runtime_plugins.tg_generated_env.native_file_dependencies import NativeFileDependencies
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for folder in ('old','new'):
                (root/folder).mkdir();(root/folder/'shape.stl').write_bytes(folder.encode())
            for settings in ('<compiler meshdir="old"/><compiler assetdir="new"/>','<compiler assetdir="old" meshdir="new"/>'):
                tree=ET.fromstring('<mujoco>'+settings+'<asset><mesh name="shape" file="shape.stl"/></asset></mujoco>')
                deps=NativeFileDependencies(tree,root,[root]);self.assertEqual(next(iter(deps.assets.values())),(root/'new/shape.stl').resolve())
            (root/'part.xml').write_text('<mujocoinclude><compiler angle="radian"/></mujocoinclude>')
            with self.assertRaisesRegex(ValueError,'already included'):
                NativeFileDependencies(ET.fromstring('<mujoco><include file="part.xml"/><include file="part.xml"/></mujoco>'),root,[root])
    def test_absolute_compiler_directory_needs_no_external_source_base(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'shape.stl').write_bytes(b'actual geometry')
            raw='<mujoco><compiler meshdir="'+str(root)+'"/><asset><mesh name="shape" file="shape.stl"/></asset></mujoco>'
            refs=export_native_model(SimpleNamespace(model=SimpleNamespace(get_xml=lambda:raw)),root/'out',[root])
            self.assertEqual(len(refs),2)
