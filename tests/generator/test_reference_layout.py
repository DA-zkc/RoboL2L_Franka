import unittest
from task_generator.reference_layout import source_component_entities

class ReferenceLayoutTests(unittest.TestCase):
    def test_partition_includes_background_entities(self):
        config={'definition':{'composition':{'stages':[]},'entities':[{'id':name} for name in ['component_0_object','component_0_background','component_1_object','component_1_fixture']]}}
        self.assertEqual(source_component_entities(config),[['component_0_object','component_0_background'],['component_1_object','component_1_fixture']])
        config['definition']['entities'].append({'id':'unbound_background'})
        with self.assertRaisesRegex(ValueError,'explicit source component'):source_component_entities(config)

    def test_fixture_goal_frame_audit_rejects_untranslated_world_target(self):
        from task_generator.reference_layout import audit_reference_fixture_goal_frames
        config={'definition':{'goal':{'conditions':[dict(id='c',subject='device',predicate='joint_in_state',profile_ref='p')]}}}
        native={'profiles':{'p':dict(joint_ref='device_joint',axis=[0,0,1],target_interval=[0,1])}}
        self.assertEqual(audit_reference_fixture_goal_frames(config,native,[dict(entity='device')])[0]['explicit_world_fields'],[])
        native['profiles']['p']['world_position_m']=[0,0,1]
        with self.assertRaisesRegex(ValueError,'explicit world-profile translation'):audit_reference_fixture_goal_frames(config,native,[dict(entity='device')])

        del native['profiles']['p']['world_position_m']
        native['profiles']['p']['geometry']={'frame':{'coordinate_system':'world'}}
        with self.assertRaisesRegex(ValueError,'explicit world-profile translation'):audit_reference_fixture_goal_frames(config,native,[dict(entity='device')])

    def test_settling_protocol_accepts_actual_entry_and_complete_hold_window(self):
        from task_generator.reference_layout import validate_layout_settling_protocol
        validate_layout_settling_protocol({'duration_s':.5}, [{'initial':{'time_s':.5}}])
        validate_layout_settling_protocol({'duration_s':1.5}, [{'initial_hold':{'initial_time_s':.5,'duration_s':1.,'rows':[{'time_s':1.5}]}}])
        for duration, observations in [(1.5,[{'initial':{'time_s':.5}}]), (1.5,[{'initial_hold':{'initial_time_s':.5,'duration_s':1.,'rows':[{'time_s':1.4}]}}]), (1.5,[{'initial_hold':{'initial_time_s':.5,'duration_s':-1.,'rows':[{'time_s':1.5}]}}])]:
            with self.assertRaises(ValueError):validate_layout_settling_protocol({'duration_s':duration}, observations)
