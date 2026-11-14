import threading
import time
import unittest
from task_generator.acceptance import run_job_graph

class EarlyStopScheduleTests(unittest.TestCase):
    def test_full_concurrency_cancels_slow_remainder_after_fifteen_passes(self):
        class Driver:
            def __init__(self): self.done=0;self.started=[];self.lock=threading.Lock();self.barrier=threading.Barrier(20)
            def remaining_seed_demand(self,job):
                if job["stage"]!="seed":return None
                with self.lock:return max(0,15-self.done)
            def execute(self,job):
                if job["stage"]=="seed":
                    with self.lock:self.started.append(job["case_id"])
                    self.barrier.wait(timeout=2)
                    if int(job["case_id"][1:])>=15:
                        from task_generator.scene_budget import cancellable_heartbeat
                        heartbeat=cancellable_heartbeat(lambda:None)
                        for _ in range(500):
                            heartbeat();time.sleep(.01)
                    with self.lock:self.done+=1
                return dict(status="pass")
        driver=Driver()
        jobs=[dict(case_id="s"+str(i),task_case="t",stage="seed",dependencies=[]) for i in range(20)]
        jobs.append(dict(case_id="finish",task_case="t",stage="finish_block",dependencies=[x["case_id"] for x in jobs]))
        rows=run_job_graph(jobs,driver.execute,slots=20)
        self.assertEqual(len(driver.started),20)
        self.assertEqual(sum(bool(r.get("cancelled_after_seed_target")) for r in rows),5)
        self.assertEqual(rows[-1]["status"],"pass")
