import os
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires source MuJoCo model')
class SourceJointMetadataTests(unittest.TestCase):
    def test_native_reference_coordinates_and_passive_constraints_are_public(self):
        from task_generator.source_joint_metadata import measure_source_joint_constraints
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'model.xml'
            path.write_text('<mujoco><compiler angle="radian"/><worldbody><body><joint name="a" range="-1 1" limited="true" ref=".2"/><geom size=".1"/><body><joint name="b" type="slide" range="-.2 .2" limited="true" ref=".01"/><geom size=".1"/></body></body></worldbody><equality><joint joint1="a" joint2="b" polycoef="0 10 0 0 0"/></equality></mujoco>')
            ref=file_ref(path)
            asset=dict(procedural_xml=ref,source_hashes={str(path):ref['sha256']},scalar_joints=[dict(joint_ref='{entity}_a',joint_type='hinge',limits=[-1,1]),dict(joint_ref='{entity}_b',joint_type='slide',limits=[-.2,.2])])
            result=measure_source_joint_constraints(asset)
            self.assertEqual([r['qpos0'] for r in result['joints']],[.2,.01])
            self.assertEqual(result['equalities'][0]['joint2'],'{entity}_b')
            self.assertEqual(result['equalities'][0]['polycoef'],[0,10,0,0,0])
            self.assertFalse(result['qualified'])
            asset['scalar_joints'][0]['limits']=[-2,2]
            with self.assertRaisesRegex(ValueError,'declaration'):measure_source_joint_constraints(asset)
