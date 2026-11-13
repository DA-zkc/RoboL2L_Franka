import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo and original SDK')
class NativeSerializedEqualityTests(unittest.TestCase):
    def test_sdk_merge_preserves_repeated_source_sections_and_coupling(self):
        import mujoco
        from robosuite.models.base import MujocoXML
        from runtime_plugins.tg_generated_env.procedural_asset import register_procedural_asset
        xml='''<mujoco><asset/><worldbody><body name="envelope"><body name="root"><body name="knob"><joint name="knob_joint" type="hinge"/><geom name="knob_geom" type="sphere" size=".02" mass=".1"/></body><body name="burner" pos=".1 0 0"><joint name="burner_joint" type="slide"/><geom name="burner_geom" type="sphere" size=".02" mass=".1"/></body></body></body></worldbody><equality><joint name="coupling" joint1="knob_joint" joint2="burner_joint" polycoef="0 174 0 0 0"/></equality><equality/></mujoco>'''
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'object.xml';path.write_text(xml)
            source=mujoco.MjModel.from_xml_path(str(path));self.assertEqual(source.neq,1)
            cls=register_procedural_asset('tg_test_serialized_equality',path)
            obj=cls(name='probe')
            self.assertEqual(len(obj.equality),1)
            scene=Path(directory)/'scene.xml';scene.write_text('<mujoco><worldbody/></mujoco>')
            combined=MujocoXML(str(scene));combined.merge(obj)
            model=mujoco.MjModel.from_xml_string(combined.get_xml())
            self.assertEqual(model.neq,source.neq)
            self.assertEqual(model.joint(int(model.eq_obj1id[0])).name,'probe_knob_joint')
            self.assertEqual(model.joint(int(model.eq_obj2id[0])).name,'probe_burner_joint')
            self.assertEqual(model.eq_data[0].tolist(),source.eq_data[0].tolist())
            self.assertEqual(path.read_text(),xml)
