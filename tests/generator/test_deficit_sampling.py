import json
from pathlib import Path
import tempfile
import unittest
from tests.generator.test_initial_state_diversity import InitialStateDiversityTests, snapshot
from task_proposer.artifacts import seal
from task_generator.verifier import combine_checks
from task_proposer.identity import canonical

class DeficitSamplingTests(unittest.TestCase):
    def test_twenty_candidates_stop_at_fifteen_distinct_passes(self):
        fixture=InitialStateDiversityTests()
        with tempfile.TemporaryDirectory() as d:
            s,check=fixture.setup_sampler(d);block=s.next_block()
            self.assertEqual(len(block),20)
            for i,seed in enumerate(block[:15]):
                s.record(fixture.report(s,check,seed),initial_state=seal(Path(d)/"states",snapshot(seed,x=i*.001)))
            result=s.finish_block()
            self.assertEqual(result["status"],"selected")
            self.assertEqual(result["selected"],block[:15])
            with self.assertRaisesRegex(ValueError,"already frozen"):s.next_block()

    def test_legacy_frozen_sampler_keeps_twenty(self):
        fixture=InitialStateDiversityTests()
        with tempfile.TemporaryDirectory() as d:
            s,_=fixture.setup_sampler(d)
            with s.store.transaction(write=True) as db:
                settings=dict(s.settings);settings.pop("sampling_policy",None)
                db.execute("UPDATE seed_samplers SET settings=?",(canonical(settings),))
            s,_=fixture.setup_sampler(d)
            self.assertEqual(len(s.next_block()),20)

    def test_late_equivalent_state_cannot_change_early_frozen_selection(self):
        fixture=InitialStateDiversityTests()
        with tempfile.TemporaryDirectory() as d:
            s,check=fixture.setup_sampler(d);block=s.next_block()
            chosen=block[1:16]
            for i,seed in enumerate(chosen):
                x=0 if i==0 else 1.5e-7 if i==1 else i*.001
                s.record(fixture.report(s,check,seed),initial_state=seal(Path(d)/"states",snapshot(seed,x=x)))
            self.assertEqual(s.remaining_seed_demand(),0)
            late=block[0]
            s.record(fixture.report(s,check,late),initial_state=seal(Path(d)/"states",snapshot(late,x=.75e-7)))
            result=s.finish_block()
            self.assertEqual(result["status"],"selected")
            self.assertEqual(result["selected"],chosen)
