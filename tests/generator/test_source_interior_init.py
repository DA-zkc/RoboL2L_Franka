import importlib.util
from pathlib import Path
import unittest


def module():
    p=Path(__file__).resolve().parents[2]/'.test-temp/prepare-source-interior-init.py'
    spec=importlib.util.spec_from_file_location('source_interior_data_preparation',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


class SourceInteriorInitializationTests(unittest.TestCase):
    def fixture(self):
        joints={};eq=[]
        for i in range(1,5):
            a='device_knob_'+str(i);b='device_burner_'+str(i)
            joints[a]=dict(limits=[-1.57,0.],qpos0=0.,joint_type='hinge');joints[b]=dict(limits=[-.009,0.],qpos0=0.,joint_type='slide')
            eq.append(dict(joint1=a,joint2=b,polycoef=[0.,174.,0.,0.,0.]))
        joints['device_switch']=dict(limits=[-.7,0.],qpos0=0.,joint_type='hinge');joints['device_light']=dict(limits=[-.05,0.],qpos0=0.,joint_type='slide');eq.append(dict(joint1='device_switch',joint2='device_light',polycoef=[0.,14.,0.,0.,0.]))
        return joints,eq

    def test_all_ten_values_are_interior_coupled_and_top_goal_stays_false(self):
        m=module();joints,eq=self.fixture();result=m.choose_interior_values(joints,eq,[dict(joint_ref='device_knob_4',target_interval=[-1.22,-.62])]);values=result['values']
        self.assertEqual(set(values),set(joints));self.assertEqual(values['device_knob_4'],-.31)
        self.assertAlmostEqual(values['device_burner_4'],-.31/174)
        for name,value in values.items():self.assertLess(joints[name]['limits'][0],value);self.assertLess(value,joints[name]['limits'][1])
        for row in eq:self.assertAlmostEqual(values[row['joint1']],row['polycoef'][1]*values[row['joint2']])
        self.assertTrue(all(row['outside_goal_projection'] for row in result['goal_false_proof']))
        self.assertAlmostEqual(next(row['feasible_interval'] for row in result['components'] if row['root_joint']=='device_knob_4')[0],-1.566)

    def test_actual_nonzero_references_are_used_without_rewriting_them(self):
        m=module();joints={'a':dict(limits=[-1.57,0.],qpos0=-.2,joint_type='hinge'),'b':dict(limits=[-.009,0.],qpos0=-.001,joint_type='slide')};eq=[dict(joint1='a',joint2='b',polycoef=[0.,174.,0.,0.,0.])]
        result=m.choose_interior_values(joints,eq,[dict(joint_ref='a',target_interval=[-1.22,-.62])]);a=result['values']['a'];b=result['values']['b']
        self.assertAlmostEqual(a-(-.2),174*(b-(-.001)));self.assertEqual(joints['a']['qpos0'],-.2)

    def test_no_internal_goal_false_component_is_an_explicit_preparation_failure(self):
        m=module();joints={'a':dict(limits=[-1.,0.],qpos0=0.,joint_type='hinge')}
        with self.assertRaisesRegex(ValueError,'no interior goal-false'):m.choose_interior_values(joints,[],[dict(joint_ref='a',target_interval=[-1.,0.])])
