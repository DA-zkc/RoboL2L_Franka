from pathlib import Path
import random
import tempfile
import unittest
from task_generator.sampling import SeedSampler
from task_generator.verifier import combine_checks
from task_proposer.artifacts import seal
from task_proposer.store import OuterStore


class SeedContinuationTest(unittest.TestCase):
    def setup_sampler(self,root,excluded=()):
        root=Path(root);store=OuterStore(root/'outer.sqlite')
        global_report=combine_checks('task','a'*64,None,'verify:v1',['model'],[self.check('model','pass')])
        sampler=SeedSampler(store,'task',root,config_hash='a'*64,profile_ref='verify:v1',
            required_checks=dict(global_checks=['model'],seed_checks=['physics','oracle']),
            global_report=seal(root/'reports',global_report),excluded=excluded,selection_rng_seed=17)
        return sampler

    def check(self,name,status):
        return dict(check_id=name,status=status,required=True,profile_ref='verify:v1',measurements=[],evidence_refs=[],reason='fixture')

    def record(self,sampler,seed,status='pass',config_hash='a'*64):
        report=combine_checks('task',config_hash,seed,'verify:v1',['physics','oracle'],
            [self.check('physics','pass'),self.check('oracle',status)])
        return sampler.record(seal(sampler.artifact_root/'reports',report))

    def test_more_than_fifteen_waits_for_full_block_then_uniform_retention(self):
        with tempfile.TemporaryDirectory() as d:
            s=self.setup_sampler(d);block=s.next_block()
            for seed in block[:19]:self.record(s,seed)
            self.assertEqual(s.finish_block()['status'],'awaiting_checks')
            self.record(s,block[-1],'unknown');result=s.finish_block()
            self.assertEqual(result['status'],'selected')
            self.assertEqual(result['selected'],sorted(random.Random(17).sample(block[:19],15)))
            self.assertEqual(result,s.finish_block())
            self.assertEqual(result,s.finish_block())

    def test_fourteen_pass_resumes_same_task_skips_unknown_and_excluded_ids(self):
        with tempfile.TemporaryDirectory() as d:
            s=self.setup_sampler(d,excluded=[1002,1005]);block=s.next_block()
            self.assertNotIn(1002,block);self.assertNotIn(1005,block)
            for i,seed in enumerate(block):self.record(s,seed,'pass' if i<14 else 'unknown')
            self.assertEqual(s.finish_block()['status'],'continue_sampling')
            resumed=self.setup_sampler(d,excluded=[1002,1005]);second=resumed.next_block()
            self.assertGreater(min(second),max(block));self.assertEqual(second,resumed.next_block())
            for seed in second:self.record(resumed,seed)
            selected=resumed.finish_block()['selected']
            self.assertEqual(len(selected),15);self.assertTrue(set(selected)<=set(block[:14]+second))

    def test_config_tamper_duplicate_conflict_and_frozen_state_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            s=self.setup_sampler(d);block=s.next_block();self.record(s,block[0])
            self.record(s,block[0])
            with self.assertRaisesRegex(ValueError,'changed'):self.record(s,block[0],'unknown')
            with self.assertRaisesRegex(ValueError,'config'):self.record(s,block[1],config_hash='b'*64)
            for seed in block[1:]:self.record(s,seed)
            result=s.finish_block()
            with self.assertRaisesRegex(ValueError,'frozen'):s.next_block()
            with self.assertRaisesRegex(ValueError,'frozen'):self.record(s,block[0])
            self.assertEqual(len(result['selected']),15)

    def test_unknown_global_never_starts_seed_sampling(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);report=combine_checks('task','a'*64,None,'verify:v1',['model'],[])
            with self.assertRaisesRegex(ValueError,'global'):
                SeedSampler(OuterStore(root/'db'),'task',root,config_hash='a'*64,profile_ref='verify:v1',
                    required_checks=dict(global_checks=['model'],seed_checks=['physics','oracle']),
                    global_report=seal(root/'reports',report),selection_rng_seed=17)
