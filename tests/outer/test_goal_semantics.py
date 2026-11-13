import copy
import unittest
from task_generator.goals import GoalTracker, PushMonitor


def goal(mode='simultaneous_terminal',edges=()):
    return dict(mode=mode,conditions=[dict(id=x,predicate='source_event',subject='item',target=None,profile_ref='goal:v1') for x in ('a','b')],
                order_edges=list(edges),process_constraints=[],checker_profile='checker:v1')


class GoalSemanticsTest(unittest.TestCase):
    def test_terminal_and_achievement_set_have_different_completion_semantics(self):
        terminal=GoalTracker(goal());cumulative=GoalTracker(goal('achievement_set'))
        for tracker in (terminal,cumulative):
            tracker.observe(dict(a=True,b=False));tracker.observe(dict(a=False,b=True))
        self.assertFalse(terminal.query()['success']);self.assertTrue(cumulative.query()['success'])
        cumulative.reset();self.assertFalse(cumulative.query()['success'])

    def test_order_is_based_on_event_history_not_dict_iteration_or_current_truth(self):
        t=GoalTracker(goal('ordered_events',[['a','b']]))
        t.observe(dict(b=True,a=False));t.observe(dict(b=True,a=True))
        self.assertFalse(t.query()['success'])
        t.observe(dict(a=True,b=False));t.observe(dict(b=True,a=True))
        self.assertTrue(t.query()['success']);self.assertEqual(t.query()['satisfied_edges'],[['a','b']])
        t.reset();t.observe(dict(a=True,b=True));self.assertFalse(t.query()['success'])

    def test_query_is_pure_and_missing_or_nonboolean_observation_fails(self):
        t=GoalTracker(goal('achievement_set'));t.observe(dict(a=True,b=False));before=copy.deepcopy(t.__dict__)
        for _ in range(3):t.query()
        self.assertEqual(t.__dict__,before)
        for bad in (dict(a=True),dict(a=True,b=1)):
            with self.assertRaises(ValueError):t.observe(bad)

    def test_cycle_is_rejected_and_checker_profile_is_exposed(self):
        with self.assertRaises(ValueError):GoalTracker(goal('ordered_events',[['a','b'],['b','a']]))
        self.assertEqual(GoalTracker(goal()).query()['checker_profile'],'checker:v1')

    def test_pushing_cannot_be_bypassed_by_lifting_or_grasping_and_reset_clears_failure(self):
        p=PushMonitor(support_height_m=.9,max_lift_m=.01)
        p.observe(bottom_height_m=.901,grasped=False)
        p.observe(bottom_height_m=1.0,grasped=False)
        p.observe(bottom_height_m=.901,grasped=False)
        self.assertFalse(p.valid)
        p.reset();p.observe(bottom_height_m=.901,grasped=True);self.assertFalse(p.valid)
        p.reset();p.observe(bottom_height_m=.901,grasped=False,contact_push=True);self.assertTrue(p.valid)
        p.reset();self.assertFalse(p.valid)

    def test_pushing_requires_observed_non_grasp_contact(self):
        p=PushMonitor(support_height_m=.9,max_lift_m=.01)
        p.observe(bottom_height_m=.901,grasped=False)
        self.assertFalse(p.valid)
        p.observe(bottom_height_m=.901,grasped=False,contact_push=True)
        self.assertTrue(p.valid)

    def test_a_valid_push_can_complete_after_initially_having_no_contact(self):
        definition=goal();definition['process_constraints']=['push:v1']
        t=GoalTracker(definition);p=PushMonitor(support_height_m=.9,max_lift_m=.01)
        p.observe(bottom_height_m=.901,grasped=False)
        t.observe(dict(a=False,b=False),process_valid=p.valid)
        p.observe(bottom_height_m=.901,grasped=False,contact_push=True)
        t.observe(dict(a=True,b=True),process_valid=p.valid)
        self.assertTrue(t.query()['success'])
        p.observe(bottom_height_m=1.1,grasped=False)
        t.observe(dict(a=True,b=True),process_valid=p.valid)
        p.observe(bottom_height_m=.901,grasped=False,contact_push=True)
        t.observe(dict(a=True,b=True),process_valid=p.valid)
        self.assertFalse(t.query()['success'])
