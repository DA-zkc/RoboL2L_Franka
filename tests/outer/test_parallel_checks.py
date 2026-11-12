import multiprocessing
import os
import unittest
from task_generator.parallel import run_jobs

_BARRIER=None


def initialize_probe(barrier):
    global _BARRIER
    _BARRIER=barrier


def parallel_probe(seed):
    _BARRIER.wait(timeout=15)
    return dict(seed=seed,pid=os.getpid())


def failing_probe(seed):
    raise ValueError('seed check failed')


class ParallelChecksTest(unittest.TestCase):
    def test_three_independent_processes_overlap_and_keep_seed_order(self):
        barrier=multiprocessing.get_context('spawn').Barrier(3)
        rows=run_jobs(parallel_probe,[1003,1001,1002],workers=3,initializer=initialize_probe,initargs=(barrier,))
        self.assertEqual([r['seed'] for r in rows],[1003,1001,1002])
        self.assertEqual(len({r['pid'] for r in rows}),3)
        self.assertNotIn(os.getpid(),{r['pid'] for r in rows})

    def test_exception_does_not_turn_into_a_successful_measurement(self):
        with self.assertRaisesRegex(ValueError,'seed check failed'):run_jobs(failing_probe,[1001],workers=1)

    def test_worker_limit_is_checked_before_starting(self):
        for count in (0,4,True):
            with self.assertRaises(ValueError):run_jobs(failing_probe,[1001],workers=count)
