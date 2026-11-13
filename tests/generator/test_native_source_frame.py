import tempfile
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from task_proposer.artifacts import file_ref


class FixedSourceReferenceTests(unittest.TestCase):
    def fixture(self,root):
        root=Path(root)
        (root/'chain.xml').write_text('<mujocoinclude><body name="arm_link0"><body name="moving"><joint name="arm_joint"/><geom type="sphere" size=".1"/></body></body></mujocoinclude>')
        (root/'source.xml').write_text('<mujoco><compiler angle="radian" eulerseq="xyz"/><default class="main"><geom friction="1"/></default><worldbody><body name="mount" pos="0 0 1.8" euler="0 0 1.57"><include file="chain.xml"/></body></worldbody></mujoco>')
        return dict(xml_ref=file_ref(root/'source.xml'),body_name='arm_link0'),[file_ref(root/'source.xml'),file_ref(root/'chain.xml')]

    def test_reference_keeps_complete_fixed_ancestor_transform_and_discards_no_task_geometry(self):
        from runtime_plugins.tg_generated_env.native_source_frame import fixed_source_reference_xml
        with tempfile.TemporaryDirectory() as d:
            frame,refs=self.fixture(d);before={r['path']:Path(r['path']).read_bytes() for r in refs}
            model=ET.fromstring(fixed_source_reference_xml(frame,refs))
            self.assertEqual(model.find('compiler').attrib,{'angle':'radian','eulerseq':'xyz'})
            self.assertEqual(model.find('worldbody/body').attrib,{'name':'mount','pos':'0 0 1.8','euler':'0 0 1.57'})
            self.assertEqual(model.find('worldbody/body/body').attrib,{'name':'arm_link0'})
            self.assertEqual(len(list(model.iter('body'))),2)
            self.assertEqual(list(model.iter('joint')),[])
            self.assertIsNone(model.find('default'))
            self.assertEqual({p:Path(p).read_bytes() for p in before},before)

    def test_multiple_compilers_merge_only_declared_frame_attributes_in_source_order(self):
        from runtime_plugins.tg_generated_env.native_source_frame import fixed_source_reference_xml
        with tempfile.TemporaryDirectory() as d:
            frame,refs=self.fixture(d);source=Path(d)/'source.xml';settings=Path(d)/'settings.xml'
            source.write_text(source.read_text().replace('<worldbody>','<compiler meshdir="meshes"/><include file="settings.xml"/><worldbody>'))
            settings.write_text('<mujocoinclude><compiler angle="degree"/><compiler eulerseq="zyx"/></mujocoinclude>')
            frame['xml_ref']=file_ref(source);refs=[frame['xml_ref'],refs[1],file_ref(settings)]
            reference=ET.fromstring(fixed_source_reference_xml(frame,refs))
            self.assertEqual(reference.find('compiler').attrib,{'angle':'degree','eulerseq':'zyx'})

    def test_missing_or_changed_include_and_moving_ancestor_are_rejected(self):
        from runtime_plugins.tg_generated_env.native_source_frame import fixed_source_reference_xml
        with tempfile.TemporaryDirectory() as d:
            frame,refs=self.fixture(d)
            with self.assertRaisesRegex(ValueError,'source frame.*evidence'):fixed_source_reference_xml(frame,refs[:1])
            chain=Path(d)/'chain.xml';chain.write_text(chain.read_text().replace('<body name="arm_link0">','<body name="arm_link0"><freejoint/>'))
            with self.assertRaisesRegex(ValueError,'hash mismatch'):fixed_source_reference_xml(frame,refs)
            refs[1]=file_ref(chain)
            with self.assertRaisesRegex(ValueError,'fixed.*joint'):fixed_source_reference_xml(frame,refs)

    def test_global_coordinate_mocap_and_unhandled_frame_ancestors_are_rejected(self):
        from runtime_plugins.tg_generated_env.native_source_frame import fixed_source_reference_xml
        for field,value in (('compiler','coordinate="global"'),('mount','mocap="true"'),('frame','pos="1 0 0"')):
            with self.subTest(field=field),tempfile.TemporaryDirectory() as d:
                frame,refs=self.fixture(d);source=Path(d)/'source.xml';raw=source.read_text()
                if field=='compiler':raw=raw.replace('<compiler ','<compiler '+value+' ')
                elif field=='mount':raw=raw.replace('<body name="mount"','<body '+value+' name="mount"')
                else:raw=raw.replace('<include file="chain.xml"/>','<frame '+value+'><include file="chain.xml"/></frame>')
                source.write_text(raw);frame['xml_ref']=file_ref(source);refs[0]=frame['xml_ref']
                with self.assertRaisesRegex(ValueError,'coordinate|mocap|ancestor'):fixed_source_reference_xml(frame,refs)
