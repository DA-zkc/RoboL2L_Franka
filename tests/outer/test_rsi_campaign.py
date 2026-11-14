import unittest
from task_generator.rsi_campaign import next_batch_allowed, validate_settings

class CampaignScheduleTests(unittest.TestCase):
    def test_four_warmup_batches_ignore_training(self):
        for begun in range(4):self.assertTrue(next_batch_allowed(begun,True,False))
        self.assertFalse(next_batch_allowed(4,True,False))
        self.assertTrue(next_batch_allowed(4,True,True))
        self.assertFalse(next_batch_allowed(12,True,True))
    def test_no_new_batch_before_previous_proposal_pipeline_finishes(self):
        self.assertFalse(next_batch_allowed(1,False,True))
    def test_wrong_model_and_budget_rejected(self):
        import json
        from pathlib import Path
        s=json.loads((Path(__file__).resolve().parents[2]/'configs/rsi-lq-12x3.json').read_text())
        validate_settings(s)
        s['resources']['native_parallel']['max_gpu_scenes']=32
        with self.assertRaises(ValueError):validate_settings(s)

class PersistentDriverTests(unittest.TestCase):
    def test_four_batches_before_feedback_then_resume_to_twelve(self):
        import json,tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from task_proposer.store import OuterStore
        from task_generator.rsi_campaign import CampaignDriver
        settings=json.loads((Path(__file__).resolve().parents[2]/'configs/rsi-lq-12x3.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store=OuterStore(root/'outer.sqlite',unhanded_limit=12)
            with store.transaction(write=True) as db:db.execute('CREATE TABLE coordinator_batches(id TEXT PRIMARY KEY)')
            states={}
            def begin(snapshot,batch):
                states[batch]=dict(status='resolved',requests=[],approved_tasks=[],resolved_tasks=[])
                with store.transaction(write=True) as db:db.execute('INSERT INTO coordinator_batches VALUES(?)',(batch,))
                return states[batch]
            runtime=SimpleNamespace(root=root,store=store,coordinator=SimpleNamespace(status=lambda b:states[b]),snapshot=lambda capacity: {},begin=begin,take_deliveries=lambda capacity:[])
            spec=dict(settings['resources'],campaign_root=str(root),workers=[])
            driver=CampaignDriver(spec,settings,runtime=runtime)
            driver.training_terminal=lambda batch:False
            try:
                for _ in range(8):driver.tick()
                self.assertEqual(len(driver.batches()),4)
            finally:driver.close()
            resumed=CampaignDriver(spec,settings,runtime=runtime)
            resumed.training_terminal=lambda batch:True
            try:
                for _ in range(20):status=resumed.tick()
                self.assertEqual(len(resumed.batches()),12)
                self.assertEqual(status['status'],'complete')
            finally:resumed.close()
            changed=json.loads(json.dumps(spec));changed['workers']=[dict(worker_id='different')]
            with self.assertRaises(ValueError):CampaignDriver(changed,settings,runtime=runtime)

class RecoveryAndMetaTests(unittest.TestCase):
    def test_stale_snapshot_retried_without_model_callback(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from task_proposer.store import OuterStore
        from task_generator.rsi_campaign import CampaignDriver
        with tempfile.TemporaryDirectory() as tmp:
            store=OuterStore(Path(tmp)/'s.db')
            with store.transaction(write=True) as db:
                db.execute('CREATE TABLE coordinator_batches(id TEXT)')
                db.execute('CREATE TABLE rsi_campaign_batches(number INTEGER PRIMARY KEY,batch_id TEXT)')
            calls=[]
            def begin(snapshot,batch):
                calls.append(snapshot)
                if len(calls)==1:raise ValueError('stale outer snapshot')
                return dict(status='awaiting_model')
            driver=CampaignDriver.__new__(CampaignDriver)
            driver.runtime=SimpleNamespace(store=store,snapshot=lambda capacity:len(calls),begin=begin)
            self.assertEqual(driver._start_batch(1)['status'],'batch_started')
            self.assertEqual(calls,[0,1])

    def test_unknown_api_is_not_retried_but_persisted_response_recovers(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from task_proposer.store import OuterStore
        from task_generator.rsi_campaign import CampaignDriver
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store=OuterStore(root/'s.db')
            with store.transaction(write=True) as db:db.execute('CREATE TABLE rsi_campaign_errors(job TEXT PRIMARY KEY,error TEXT)')
            calls=[]
            def step(batch,*,execute_model):
                self.assertFalse(execute_model);calls.append(batch);return dict(status='resolved')
            driver=CampaignDriver.__new__(CampaignDriver);driver.errors={'model:rsi-01':'lost host'}
            driver.runtime=SimpleNamespace(store=store,pipeline=SimpleNamespace(root=root),coordinator=SimpleNamespace(status=lambda b:dict(requests=[dict(request_id='known')])),model_step=step)
            driver._recover_known_model_results();self.assertEqual(calls,[]);self.assertTrue(driver.errors)
            (root/'known.response.json').write_text('{}')
            driver._recover_known_model_results();self.assertEqual(calls,['rsi-01']);self.assertEqual(driver.errors,{})

    def test_latest_meta_verifies_document_hashes(self):
        import tempfile,json
        from pathlib import Path
        from acv.loop import BranchStore
        from task_proposer.artifacts import file_ref
        from task_generator.business_runtime import latest_meta_context
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store=BranchStore(root/'original')
            with store.transaction(create=True):pass
            self.assertEqual(latest_meta_context(store)['version'],0)
            doc=root/'meta.md';doc.write_text('accepted guidance')
            meta=root/'revision.json';meta.write_text(json.dumps(dict(version=1,documents={'meta.md':'accepted guidance'},document_files={'meta.md':file_ref(doc)},source_entries={},source_entry_ids=[],unresolved_conflicts=[])))
            with store.transaction() as db:db.execute('INSERT INTO meta_revisions VALUES(?,?)',(1,json.dumps(file_ref(meta))))
            self.assertEqual(latest_meta_context(store)['documents']['meta.md'],'accepted guidance')
            doc.write_text('changed')
            with self.assertRaises(ValueError):latest_meta_context(store)

    def test_close_signals_running_job_before_waiting(self):
        import threading,time
        from concurrent.futures import ThreadPoolExecutor
        from task_generator.rsi_campaign import CampaignDriver
        from task_generator.scene_budget import cancellable_heartbeat
        driver=CampaignDriver.__new__(CampaignDriver)
        driver.cancel=threading.Event();driver.pool=ThreadPoolExecutor(1);driver.running={};driver.errors={}
        entered=threading.Event()
        def job():
            heartbeat=cancellable_heartbeat(lambda:None);entered.set()
            while True:heartbeat();time.sleep(.01)
        driver._submit('training:test',job)
        self.assertTrue(entered.wait(2));driver.close()
        self.assertTrue(driver.cancel.is_set())
        with self.assertRaises(RuntimeError):driver.running['training:test'].result()

class ProjectionBlockerTests(unittest.TestCase):
    def test_projection_blocker_is_not_cleared_as_recovered(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from task_proposer.store import OuterStore
        from task_generator.rsi_campaign import CampaignDriver
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store=OuterStore(root/'s.db')
            with store.transaction(write=True) as db:
                db.execute('CREATE TABLE rsi_campaign_errors(job TEXT PRIMARY KEY,error TEXT)')
                db.execute('INSERT INTO rsi_campaign_errors VALUES(?,?)',('model:rsi-01','missing support path'))
            driver=CampaignDriver.__new__(CampaignDriver);driver.errors={'model:rsi-01':'missing support path'}
            driver.runtime=SimpleNamespace(store=store,pipeline=SimpleNamespace(root=root),coordinator=SimpleNamespace(status=lambda b:dict(requests=[])),model_step=lambda *a,**k:dict(status='unavailable_inputs',diagnostics=[dict(reason='missing support path')]))
            driver._recover_known_model_results()
            self.assertIn('model:rsi-01',driver.errors)
            with store.transaction() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM rsi_campaign_errors').fetchone()[0],1)
