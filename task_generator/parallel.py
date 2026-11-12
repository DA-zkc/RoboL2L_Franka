"""Bounded independent checks; never fork a process holding a live EGL context."""
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from task_proposer.contracts import require


def run_jobs(function,jobs,*,workers=3,initializer=None,initargs=()):
    """Standalone check budget, at most three scenes across this executor.

    The outer coordinator must allocate these same slots globally; do not nest
    a three-worker pool in each of three task workers. Results retain input order
    and exceptions propagate rather than fabricating a qualified seed.
    """
    require(type(workers) is int and 1<=workers<=3,'external check worker count must be 1–3')
    with ProcessPoolExecutor(max_workers=workers,mp_context=multiprocessing.get_context('spawn'),
                             initializer=initializer,initargs=initargs) as executor:
        return list(executor.map(function,jobs,chunksize=1))
