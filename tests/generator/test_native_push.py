import unittest
from task_generator.native_push import judge_push_probe


class NativePushTests(unittest.TestCase):
    def test_local_push_requires_actual_force_contact_motion_and_no_lift(self):
        profile={'support_height_m':.8,'max_lift_m':.01}
        row={'bottom_height_m':.8,'grasped':False,'contact_push':True,'position_m':[.003,0,.82],'physics_pass':True}
        result=judge_push_probe([row],initial_position_m=[0,0,.82],direction=[1,0,0],minimum_displacement_m=.002,profile=profile)
        self.assertEqual(result['status'],'pass')
        for change in ({'contact_push':False},{'grasped':True},{'bottom_height_m':.82},{'physics_pass':False},{'position_m':[0,.003,.82]}):
            with self.subTest(change=change):
                self.assertEqual(judge_push_probe([dict(row,**change)],initial_position_m=[0,0,.82],direction=[1,0,0],minimum_displacement_m=.002,profile=profile)['status'],'unknown')

    def test_empty_or_static_observation_does_not_prove_local_push(self):
        result=judge_push_probe([],initial_position_m=[0,0,0],direction=[1,0,0],minimum_displacement_m=.002,profile={'support_height_m':0,'max_lift_m':.01})
        self.assertEqual(result['status'],'unknown')

    def test_replay_keeps_measured_velocity_actions_and_physics_step_count(self):
        from types import SimpleNamespace
        from task_generator.native_push import push_probe_frames
        model=SimpleNamespace(njnt=2,jnt_qposadr=[0,1],jnt_type=[3,0],joint=lambda j:SimpleNamespace(name=['arm','object'][j]))
        probe={'policy_actions':[{'time_s':0.,'action':[.1,-1.]},{'time_s':.004,'action':[.05,-1.]}],'rows':[{'time_s':.008}],'physics_timestep_s':.002,'initial_qpos':[.2,1,2,3,1,0,0,0],'initial_qvel':[.5]*7,'samples_checked':4}
        frames=push_probe_frames(SimpleNamespace(model=model),{'status':'pass','candidate':{'gripper_target':-.94},'attempts':[{'probe':probe}]})
        self.assertEqual([frame['physics_steps'] for frame in frames],[2,2])
        self.assertEqual(frames[0]['native_qvel'],[.5]*7)
        self.assertEqual(frames[0]['native_gripper_target'],-.94)
        self.assertNotIn('native_gripper_target',frames[1])
        self.assertEqual(frames[0]['joint_values']['object'],[1,2,3,1,0,0,0])
        self.assertEqual(frames[1]['joint_values'],{})
        self.assertTrue(all(frame['reset_velocities'] is False for frame in frames))
        with self.assertRaises(ValueError):push_probe_frames(SimpleNamespace(model=model),{'status':'unknown','attempts':[]})
