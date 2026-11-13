"""Native fixed-reference measurements, including the immutable D4RL source."""
import math
import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from task_proposer.artifacts import file_ref


def _xml_include_evidence(path):
    refs={};active=set()
    def visit(path):
        path=Path(path).resolve(strict=True)
        if path in active:raise ValueError('cyclic source XML include')
        if path in refs:return
        active.add(path);refs[path]=file_ref(path)
        for item in ET.parse(path).iter('include'):
            child=Path(item.get('file'))
            visit(child if child.is_absolute() else path.parent/child)
        active.remove(path)
    visit(path);return list(refs.values())


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires actual MuJoCo')
class NativeSourceFrameTests(unittest.TestCase):
    def test_native_reference_preserves_rotated_ancestor_and_degree_axisangle(self):
        from runtime_plugins.tg_generated_env.native_source_frame import read_fixed_source_body_pose
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source.xml';included=root/'chain.xml'
            source.write_text('<mujoco><compiler angle="degree" eulerseq="zyx"/><default class="main"><geom friction="1"/></default><worldbody><body name="mount" pos="1 2 3" quat=".7071067811865476 0 0 .7071067811865475"><include file="chain.xml"/></body></worldbody></mujoco>')
            included.write_text('<mujocoinclude><body name="arm_link0" pos="1 0 0" axisangle="0 0 1 90"><body name="actuated"><joint/><geom type="sphere" size=".1"/></body></body></mujocoinclude>')
            refs=_xml_include_evidence(source);before={r['path']:Path(r['path']).read_bytes() for r in refs}
            actual=read_fixed_source_body_pose(dict(xml_ref=file_ref(source),body_name='arm_link0'),refs)
            for got,want in zip(actual['position_m'],[1.,3.,3.]):self.assertAlmostEqual(got,want,places=12)
            self.assertAlmostEqual(abs(actual['quaternion_wxyz'][3]),1.,places=12)
            self.assertTrue(all(abs(x)<1e-12 for x in actual['quaternion_wxyz'][:3]))
            self.assertEqual({p:Path(p).read_bytes() for p in before},before)

    def test_native_multiple_compiler_overrides_match_the_full_reference_model(self):
        import mujoco
        from runtime_plugins.tg_generated_env.native_source_frame import read_fixed_source_body_pose
        pairs=[('<compiler angle="radian" eulerseq="xyz"/>','<compiler meshdir="unused"/>'),('<compiler angle="degree" eulerseq="xyz"/>','<compiler angle="radian"/>'),('<compiler angle="radian" eulerseq="xyz"/>','<compiler angle="degree" eulerseq="zyx"/>')]
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source.xml'
            for first,last in pairs:
                with self.subTest(first=first,last=last):
                    source.write_text('<mujoco>'+first+last+'<worldbody><body name="base" euler=".2 .3 1.57"/></worldbody></mujoco>')
                    model=mujoco.MjModel.from_xml_path(str(source));data=mujoco.MjData(model);mujoco.mj_forward(model,data)
                    actual=read_fixed_source_body_pose(dict(xml_ref=file_ref(source),body_name='base'),[file_ref(source)])
                    self.assertEqual(actual['position_m'],data.xpos[1].tolist())
                    self.assertEqual(actual['quaternion_wxyz'],data.xquat[1].tolist())

    @unittest.skipUnless(os.environ.get('TG_REFERENCE_D4RL_XML'),'requires explicitly selected immutable D4RL XML')
    def test_actual_legacy_d4rl_source_reference_is_locked_and_measured(self):
        from runtime_plugins.tg_generated_env.native_source_frame import read_fixed_source_body_pose
        source=Path(os.environ['TG_REFERENCE_D4RL_XML']).resolve(strict=True)
        refs=_xml_include_evidence(source);before={r['path']:Path(r['path']).read_bytes() for r in refs}
        actual=read_fixed_source_body_pose(dict(xml_ref=file_ref(source),body_name='panda0_link0'),refs)
        for got,want in zip(actual['position_m'],[0.,0.,1.8]):self.assertAlmostEqual(got,want,places=12)
        expected=[math.cos(1.57/2),0.,0.,math.sin(1.57/2)]
        self.assertAlmostEqual(abs(sum(a*b for a,b in zip(actual['quaternion_wxyz'],expected))),1.,places=12)
        self.assertGreater(len(refs),1,'the actual source include chain must be measured')
        self.assertEqual({p:Path(p).read_bytes() for p in before},before)
