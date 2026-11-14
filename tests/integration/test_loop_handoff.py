"""Original BranchStore crash/retry contract with a nonexecuting Player port."""
import tempfile
import unittest
from pathlib import Path
from tests.generator.test_frozen_delivery import bundle
from task_generator.freeze import freeze_task
from task_proposer.artifacts import read_ref, publish
from acv.loop import BranchStore
from tests.test_branch_loop import FakePlayer
import json


class CampaignPlayer(FakePlayer):
    def prepare(self,cycle,ctx,model,effort,campaign_settings=None):
        from player.context import read_campaign
        return super().prepare(cycle,ctx,model,effort,read_campaign(Path(ctx['run_root'])))


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve();self.store,self.kwargs=bundle(self.root)
        self.frozen=freeze_task(self.store,**self.kwargs)
        self.campaign=dict(dev_seeds=list(range(51,66)),unseen_seeds=[8,9],heldout_count=50,seed_workers=7,prior_skill_library=None,custom_runner_setting='preserve')
        self.cpath=self.root/'source-campaign.json';self.cpath.write_text(json.dumps(self.campaign))
        self.runner=dict(campaign_path=str(self.cpath),run_root=str(self.root/'runs'),aspire_root=str(self.root/'aspire'),gpu='2',model='offline-test',effort='high',fixed_rounds=3)

    def test_prepare_preserves_runner_settings_and_uses_exact_seeds(self):
        from task_generator.delivery import prepare_delivery
        delivery=prepare_delivery(self.frozen,self.runner);doc=delivery.revalidate()
        campaign=read_ref(doc['campaign'])
        self.assertEqual(campaign,dict(self.campaign,dev_seeds=self.frozen.seeds))
        self.assertEqual(prepare_delivery(self.frozen,self.runner).document,delivery.document)
        Path(doc['campaign']['path']).write_text('{}')
        with self.assertRaises(ValueError):delivery.revalidate()

    def test_crash_after_original_start_reconciles_same_branch(self):
        from task_generator.delivery import prepare_delivery,start_or_reconcile
        delivery=prepare_delivery(self.frozen,self.runner);player=CampaignPlayer();original=BranchStore(self.root/'inner',player=player)
        class Crash:
            def status(self,branch):return original.status(branch)
            def start(self,*a,**kw):
                original.start(*a,**kw)
                raise RuntimeError('simulated outer crash')
        with self.assertRaisesRegex(RuntimeError,'outer crash'):start_or_reconcile(delivery,Crash())
        result=start_or_reconcile(delivery,original)
        self.assertEqual(result['status'],'awaiting_runner')
        self.assertEqual(player.prepare_calls,1)
        self.assertEqual(start_or_reconcile(delivery,original),result)
        self.assertEqual(original.status(result['branch_id'])['max_rounds'],3)

    def test_queue_requires_verified_frozen_task_and_current_capacity(self):
        from task_proposer.queue import DeliveryQueue
        queue=DeliveryQueue(self.store)
        with self.assertRaises(ValueError):queue.mark_ready({'status':'ready'},self.runner)
        queue.mark_ready(self.frozen,self.runner)
        self.assertEqual(queue.take_ready(dict(snapshot_id='expired',expires_at=0,available_slots=2)),[])
        snapshot=dict(snapshot_id='now',expires_at=self.store.clock()+30,available_slots=1)
        available=queue.take_ready(snapshot)
        self.assertEqual(len(available),1)
        self.assertEqual(queue.take_ready(snapshot),[])
        self.assertEqual(self.store.snapshot()['tasks'][0]['state'],'delivering')

    def test_runner_ack_required_and_capacity_snapshot_cannot_be_reused(self):
        from task_proposer.queue import DeliveryQueue
        from task_generator.delivery import start_or_reconcile
        from task_proposer.artifacts import seal
        queue=DeliveryQueue(self.store);delivery=queue.mark_ready(self.frozen,self.runner)
        snapshot=dict(snapshot_id='capacity-once',expires_at=self.store.clock()+30,available_slots=1)
        queue.take_ready(snapshot)
        with self.assertRaises(ValueError):queue.ack_started(delivery.document['delivery_id'],delivery.document['branch_id'],seal(self.root,{'status':'started'}))
        result=start_or_reconcile(delivery,BranchStore(self.root/'inner',player=CampaignPlayer()))
        queue.record_handoff(delivery.document['delivery_id'],result)
        self.assertEqual(self.store.snapshot()['tasks'][0]['state'],'delivering')
        ack=seal(self.root,dict(schema_version='runner_started_v1',status='started',delivery_id=result['delivery_id'],branch_id=result['branch_id'],runner_id='offline-test',started_at='fixture-time',handoff_receipt=result['receipt']))
        queue.ack_started(result['delivery_id'],result['branch_id'],ack)
        queue.ack_started(result['delivery_id'],result['branch_id'],ack)
        self.assertEqual(self.store.snapshot()['tasks'][0]['state'],'delivered')
        # A consumed capacity snapshot remains consumed even after acknowledgement.
        with self.store.transaction() as db:
            events=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE kind='delivery.taken'")]
        self.assertEqual(len(events),1)
        # The same snapshot with new contents must be rejected, not expand capacity.
        with self.assertRaises(ValueError):queue.take_ready(dict(snapshot,available_slots=3))

    def assert_validation_does_not_hold_writer(self, phase):
        import sqlite3
        from unittest.mock import patch
        from task_proposer.queue import DeliveryQueue
        from task_generator.delivery import start_or_reconcile
        from task_proposer.artifacts import seal
        queue=DeliveryQueue(self.store);delivery=queue.mark_ready(self.frozen,self.runner)
        snapshot=dict(snapshot_id='parallel',expires_at=self.store.clock()+30,available_slots=1)
        if phase!='take':queue.take_ready(snapshot)
        result=start_or_reconcile(delivery,BranchStore(self.root/'inner',player=CampaignPlayer()))
        if phase=='ack':queue.record_handoff(delivery.document['delivery_id'],result)
        original=queue._envelope
        def validate(record):
            # Model another worker renewing its lease while evidence is checked.
            with sqlite3.connect(self.store.path,timeout=0) as other:
                other.execute("INSERT INTO events(kind,payload) VALUES('concurrent.heartbeat','{}')")
            return original(record)
        with patch.object(queue,'_envelope',side_effect=validate):
            if phase=='take':self.assertEqual(len(queue.take_ready(snapshot)),1)
            elif phase=='handoff':queue.record_handoff(result['delivery_id'],result)
            else:
                ack=seal(self.root,dict(schema_version='runner_started_v1',status='started',delivery_id=result['delivery_id'],branch_id=result['branch_id'],runner_id='fixture',started_at='fixture',handoff_receipt=result['receipt']))
                queue.ack_started(result['delivery_id'],result['branch_id'],ack)

    def test_take_ready_does_not_block_other_writers_during_validation(self):
        self.assert_validation_does_not_hold_writer('take')

    def test_handoff_does_not_block_other_writers_during_validation(self):
        self.assert_validation_does_not_hold_writer('handoff')

    def test_ack_does_not_block_other_writers_during_validation(self):
        self.assert_validation_does_not_hold_writer('ack')

    def test_take_commits_first_verified_candidate_before_later_expiry(self):
        from unittest.mock import patch
        from task_proposer.queue import DeliveryQueue
        queue=DeliveryQueue(self.store);delivery=queue.mark_ready(self.frozen,self.runner)
        with self.store.transaction(write=True) as db:
            row=dict(db.execute('SELECT * FROM tasks WHERE task_id=?',(delivery.document['task_id'],)).fetchone())
            row.update(task_id='second',resolved_fingerprint=None,updated_seq=row['updated_seq']+1)
            db.execute('INSERT INTO tasks('+','.join(row)+') VALUES('+','.join('?' for _ in row)+')',list(row.values()))
            payload=json.loads(db.execute('SELECT payload FROM deliveries').fetchone()[0])
            payload['bundle']['document']['task_id']='second'
            db.execute('INSERT INTO deliveries VALUES(?,?)',('second',json.dumps(payload)))
        now=[0];self.store.clock=lambda:now[0]
        def validate(record):
            now[0]+=40
            return delivery
        with patch.object(queue,'_envelope',side_effect=validate):
            result=queue.take_ready(dict(snapshot_id='two-slow',expires_at=60,available_slots=2))
        self.assertEqual(result,[delivery])
        with self.store.transaction() as db:
            self.assertEqual(db.execute("SELECT state FROM tasks WHERE task_id='second'").fetchone()[0],'ready')

    def test_concurrent_take_cannot_claim_same_delivery_twice(self):
        from unittest.mock import patch
        from task_proposer.queue import DeliveryQueue
        queue=DeliveryQueue(self.store);delivery=queue.mark_ready(self.frozen,self.runner)
        original=queue._envelope;other=[]
        def validate(record):
            other.extend(DeliveryQueue(self.store).take_ready(dict(snapshot_id='racing',expires_at=self.store.clock()+30,available_slots=1)))
            return original(record)
        with patch.object(queue,'_envelope',side_effect=validate):
            self.assertEqual(queue.take_ready(dict(snapshot_id='first',expires_at=self.store.clock()+30,available_slots=1)),[])
        self.assertEqual(len(other),1)

    def test_delivery_branch_identity_cannot_be_changed_on_retry(self):
        from task_generator.delivery import prepare_delivery
        delivery=prepare_delivery(self.frozen,self.runner)
        delivery.document['branch_id']='second_branch'
        with self.assertRaisesRegex(ValueError,'branch identity'):delivery.revalidate()

    def test_ready_transition_enforces_unique_final_physical_identity(self):
        from task_proposer.queue import DeliveryQueue
        self.store.record_resolved('other','a'*64)
        with self.assertRaisesRegex(ValueError,'duplicate resolved'):DeliveryQueue(self.store).mark_ready(self.frozen,self.runner)
        self.assertEqual(self.store.snapshot()['tasks'][0]['state'],'verifying')
