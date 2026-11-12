from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from task_proposer.store import OuterStore


def entries(batch):
    return [dict(task_id=f'{batch}-{i}',family=f'F{i:02}',purpose='coverage',gap_id=f'gap-{i}',
                 semantic_fingerprint=f'intent-{batch}-{i}') for i in range(1,4)]


class AsyncQueueTest(unittest.TestCase):
    def test_concurrent_reservations_never_exceed_six_and_batch_is_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'outer.sqlite';OuterStore(root)
            def reserve(i):return OuterStore(root).reserve_batch(str(i),entries(i))
            with ThreadPoolExecutor(max_workers=8) as ex:results=list(ex.map(reserve,range(8)))
            self.assertEqual(sum(r['status']=='reserved' for r in results),2)
            self.assertEqual(OuterStore(root).snapshot()['unhanded_count'],6)
            self.assertEqual(len(OuterStore(root).snapshot()['tasks']),6)

    def test_duplicate_reservation_is_idempotent_and_changed_payload_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite');a=s.reserve_batch('one',entries('one'))
            self.assertEqual(a,s.reserve_batch('one',entries('one')))
            changed=entries('one');changed[0]['family']='F09'
            with self.assertRaisesRegex(ValueError,'different'):s.reserve_batch('one',changed)
            self.assertEqual(len(s.snapshot()['tasks']),3)

    def test_three_leases_maximum_failure_skip_and_chunk_yield_independently(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite',clock=lambda:10)
            s.reserve_batch('one',entries('one'));s.reserve_batch('two',entries('two'))
            leases=[s.take_worker(f'w{i}') for i in range(3)]
            self.assertIsNone(s.take_worker('w4'))
            s.finish_worker(leases[0],'generated')
            s.finish_worker(leases[1],'skip',reason='unsupported')
            next_lease=s.take_worker('w4')
            self.assertNotEqual(next_lease['task_id'],leases[0]['task_id'])
            self.assertIsNotNone(s.take_worker('w5'))
            self.assertEqual(s.snapshot()['unhanded_count'],5)

    def test_expired_worker_is_recovered_and_old_receipt_cannot_mutate_state(self):
        with tempfile.TemporaryDirectory() as d:
            now=[10];s=OuterStore(Path(d)/'outer.sqlite',clock=lambda:now[0])
            s.reserve_batch('one',entries('one'));old=s.take_worker('worker',lease_seconds=2)
            now[0]=20;new=s.take_worker('replacement')
            self.assertEqual(old['task_id'],new['task_id']);self.assertNotEqual(old['token'],new['token'])
            with self.assertRaisesRegex(ValueError,'stale'):s.finish_worker(old,'skip',reason='late result')
            s.finish_worker(new,'generated')

    def test_resolved_identity_unique_but_proposal_intents_can_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite');rows=entries('one')
            rows[1]['semantic_fingerprint']=rows[0]['semantic_fingerprint']
            s.reserve_batch('one',rows)
            s.record_resolved(rows[0]['task_id'],'a'*64)
            s.record_resolved(rows[0]['task_id'],'a'*64)
            with self.assertRaisesRegex(ValueError,'duplicate'):s.record_resolved(rows[1]['task_id'],'a'*64)
            with self.assertRaisesRegex(ValueError,'changed'):s.record_resolved(rows[0]['task_id'],'b'*64)

    def test_stable_evidence_ingestion_and_gap_response_are_one_transaction(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite');fact=dict(id='e1',kind='metric',summary='5/15',artifact=None)
            a=s.record_evidence(fact);self.assertEqual(a,s.record_evidence(fact))
            with self.assertRaisesRegex(ValueError,'changed'):s.record_evidence(dict(fact,summary='14/15'))
            s.save_gaps([dict(gap_id='gap-1',state='open',last_response_seq=None)])
            s.reserve_batch('one',entries('one'))
            snap=s.snapshot();gap=snap['gaps'][0]
            self.assertEqual(gap['state'],'responded');self.assertIsNotNone(gap['last_response_seq'])
            seq=gap['last_response_seq'];s.reserve_batch('one',entries('one'))
            self.assertEqual(s.snapshot()['gaps'][0]['last_response_seq'],seq)

    def test_reordering_queued_tasks_does_not_interrupt_running_worker(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite');s.reserve_batch('one',entries('one'))
            lease=s.take_worker('first');s.reprioritize({'one-3':0,'one-2':1,'one-1':99})
            self.assertEqual(s.take_worker('second')['task_id'],'one-3')
            s.finish_worker(lease,'generated')
            self.assertEqual(next(x for x in s.snapshot()['tasks'] if x['task_id']==lease['task_id'])['state'],'verifying')

    def test_long_checks_can_renew_without_becoming_a_total_run_budget(self):
        with tempfile.TemporaryDirectory() as d:
            now=[10];s=OuterStore(Path(d)/'outer.sqlite',clock=lambda:now[0]);s.reserve_batch('one',entries('one'))
            lease=s.take_worker('worker',lease_seconds=2)
            now[0]=11;renewed=s.renew_worker(lease,lease_seconds=100)
            self.assertEqual(renewed['token'],lease['token'])
            now[0]=50;s.finish_worker(renewed,'generated')

    def test_stale_gap_snapshot_cannot_erase_an_atomic_reservation_response(self):
        with tempfile.TemporaryDirectory() as d:
            s=OuterStore(Path(d)/'outer.sqlite')
            old=dict(gap_id='gap-1',state='open',last_response_seq=None)
            s.save_gaps([old]);snap=s.snapshot();s.reserve_batch('one',entries('one'))
            with self.assertRaisesRegex(ValueError,'stale'):
                s.save_gaps([old],expected_seq=snap['snapshot_seq'])
            s.save_gaps([old])
            self.assertEqual(s.snapshot()['gaps'][0]['state'],'responded')

    def test_opening_store_does_not_leak_a_database_connection(self):
        connections=[]
        class TrackingStore(OuterStore):
            def _connect(self):
                db=super()._connect();connections.append(db);return db
        with tempfile.TemporaryDirectory() as d:
            TrackingStore(Path(d)/'outer.sqlite')
            try:
                with self.assertRaises(sqlite3.ProgrammingError):connections[0].execute('SELECT 1')
            finally:connections[0].close()
