import unittest
from types import SimpleNamespace
from task_generator.native_context import bind_entities


class NativeBindingTests(unittest.TestCase):
    def test_missing_native_id_never_indexes_last_body(self):
        row=dict(entity='object',body='missing',joints=[],sites=[],geoms=['actual'])
        model=SimpleNamespace(body_name2id=lambda n:-1,geom_name2id=lambda n:0)
        with self.assertRaisesRegex(ValueError,'native binding'):
            bind_entities(SimpleNamespace(sim=SimpleNamespace(model=model)),[row])

    def test_reset_goal_check_requires_every_condition_not_only_tracked_subset(self):
        from task_generator.native_context import initial_goal_false
        context=SimpleNamespace(config={'definition':{'goal':{'conditions':[{'id':'stack'},{'id':'joint'}]}}},entry=SimpleNamespace(_tg_leaf_candidates={'stack':True}))
        self.assertTrue(initial_goal_false(context,{'success':False,'condition_values':{'stack':False,'joint':False}}))
        self.assertFalse(initial_goal_false(context,{'success':False,'condition_values':{'stack':False,'joint':True}}))
        self.assertFalse(initial_goal_false(context,{'success':True,'condition_values':{}}))
