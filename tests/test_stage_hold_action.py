import unittest
from types import SimpleNamespace
from unittest.mock import patch

from task_generator.stage_context import stage_plan


class StageHoldActionTests(unittest.TestCase):
    def test_complete_selected_stage_controls_hold_without_future_leakage(self):
        from task_generator.native_auto import stage_hold_action
        conditions=[dict(id='placed',predicate='on_released'),dict(id='held',predicate='lifted_held')]
        config=dict(definition=dict(goal=dict(mode='simultaneous_terminal',conditions=conditions,order_edges=[])))
        context=SimpleNamespace(config=config)
        with patch('task_generator.native_control.target_hold_action',side_effect=lambda ctx,cs: [c['id'] for c in cs]):
            self.assertEqual(stage_hold_action(context,'placed'),['placed','held'])
            config['definition']['goal'].update(mode='ordered_events',order_edges=[['placed','held']])
            self.assertEqual(stage_hold_action(context,'placed'),['placed'])
            self.assertEqual(stage_hold_action(context,'held'),['held'])
