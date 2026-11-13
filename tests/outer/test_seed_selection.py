import random
import unittest
from task_generator.seeds import select_fifteen, next_candidates, NeedMoreSeeds

class SeedsTest(unittest.TestCase):
    def test_uniform_selection_replays_and_is_not_first_fifteen(self):
        passed=list(range(1001,1021))
        a=select_fifteen(passed,random.Random(17))
        self.assertEqual(a,sorted(random.Random(17).sample(passed,15)))
        self.assertEqual(len(set(a)),15)
        self.assertNotEqual(a,passed[:15])

    def test_shortage_requests_more_instead_of_skipping_task(self):
        with self.assertRaises(NeedMoreSeeds):select_fifteen(list(range(14)),random.Random(0))

    def test_duplicate_ids_are_not_independent_candidates(self):
        with self.assertRaises(ValueError):select_fifteen([1]*20,random.Random(0))

    def test_allocator_reserves_evaluation_ids_and_continues(self):
        values,cursor=next_candidates(1001,20,{1003,1007})
        self.assertEqual(len(values),20)
        self.assertTrue({1003,1007}.isdisjoint(values))
        more,_=next_candidates(cursor,20,{1003,1007})
        self.assertTrue(set(values).isdisjoint(more))
