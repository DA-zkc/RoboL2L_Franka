import tempfile
import unittest
from pathlib import Path
from task_proposer.store import OuterStore

class CampaignCapacityTests(unittest.TestCase):
    def entries(self, batch):
        return [dict(task_id=f'{batch}-{i}',family=f'F0{i+1}',purpose='coverage',gap_id=f'g{i}',semantic_fingerprint=f'{batch}:{i}') for i in range(3)]

    def test_twelve_pending_proposals_without_training_and_durable_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'outer.sqlite'
            store=OuterStore(path,unhanded_limit=12)
            for i in range(4):self.assertEqual(store.reserve_batch(str(i),self.entries(i))['status'],'reserved')
            self.assertEqual(store.reserve_batch('4',self.entries(4))['status'],'waiting_for_capacity')
            self.assertEqual(OuterStore(path).unhanded_limit,12)
            with self.assertRaises(ValueError):OuterStore(path,unhanded_limit=6)

    def test_default_retains_six(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=OuterStore(Path(tmp)/'outer.sqlite')
            for i in range(2):self.assertEqual(store.reserve_batch(str(i),self.entries(i))['status'],'reserved')
            self.assertEqual(store.reserve_batch('2',self.entries(2))['status'],'waiting_for_capacity')

    def test_pending_native_task_is_excluded_without_skipping_it(self):
        import json
        from unittest.mock import patch
        from task_generator.worker import GeneratorWorker,WorkerCallbacks
        with tempfile.TemporaryDirectory() as tmp:
            store=OuterStore(Path(tmp)/'outer.sqlite')
            entries=self.entries('batch');store.reserve_batch('batch',entries)
            worker=GeneratorWorker(store,tmp,WorkerCallbacks(None,None,None,None))
            with store.transaction(write=True) as db:
                for e in entries:db.execute('INSERT INTO worker_jobs VALUES(?,?,?)',(e['task_id'],'{}',json.dumps(dict(status='awaiting_verification'))))
            with patch.object(store,'take_worker',return_value=None) as take:
                worker.run_once('worker',excluded_task_ids=['batch-0'])
            self.assertEqual(take.call_args.kwargs['eligible_task_ids'],['batch-1','batch-2'])
            with store.transaction() as db:self.assertEqual(db.execute('SELECT state FROM tasks WHERE task_id=?',('batch-0',)).fetchone()[0],'reserved')
