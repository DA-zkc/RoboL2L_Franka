import tempfile,unittest
from pathlib import Path
from task_proposer.store import OuterStore
from task_proposer.artifacts import seal

class CalibrationLedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.now=10.
        self.store=OuterStore(self.root/'outer.sqlite',clock=lambda:self.now)
    def ledger(self):
        from task_generator.calibration_ledger import CalibrationRequestLedger
        return CalibrationRequestLedger(self.store,self.root)
    def enqueue(self,ledger,task='one',identity=None):return ledger.enqueue(identity or {'native':'version1','scope':'actual-a'}, {'config':seal(self.root/'inputs',{'task':task})},[{'task_id':task}])
    def promotion(self):
        cat=seal(self.root/'outputs',{'catalog':'actual'});ann=seal(self.root/'outputs',{'annotations':'actual'})
        receipt=seal(self.root/'outputs',{'schema_version':'source_scoped_catalog_promotion_v1','catalog':cat,'annotations':ann})
        return dict(catalog_ref=cat,annotations_ref=ann,promotion_receipt_ref=receipt)
    def test_dedup_dependencies_durable_completion_and_acknowledged_wake(self):
        ledger=self.ledger();a=self.enqueue(ledger);b=self.enqueue(ledger,'two');self.assertEqual(a['request_id'],b['request_id'])
        claim=ledger.claim('worker',request_ids=[a['request_id']]);self.assertEqual(len(claim['dependencies']),2)
        self.assertIsNone(ledger.claim('other'))
        deps=ledger.complete(a['request_id'],claim['lease_token'],self.promotion());self.assertEqual(len(deps),2)
        reopened=self.ledger();self.assertEqual(len(reopened.pending_wakes()),2);self.assertIsNone(reopened.claim('worker'))
        reopened.ack_wake(a['request_id'],{'task_id':'one'});self.assertEqual(len(reopened.pending_wakes()),1)
        self.enqueue(reopened,'three');self.assertEqual(len(reopened.pending_wakes()),2)
    def test_expired_owner_is_fenced_renewal_and_failure_do_not_busy_retry(self):
        ledger=self.ledger();a=self.enqueue(ledger);claim=ledger.claim('a',lease_seconds=2);self.now=11.;ledger.renew(a['request_id'],claim['lease_token'],lease_seconds=3)
        self.now=13.;self.assertIsNone(ledger.claim('b'));self.now=15.;new=ledger.claim('b')
        with self.assertRaises(ValueError):ledger.complete(a['request_id'],claim['lease_token'],self.promotion())
        ledger.fail(a['request_id'],new['lease_token'],'missing actual negative control',retryable=True)
        self.assertIsNone(ledger.claim('b'))
        with self.assertRaises(ValueError):ledger.retry(a['request_id'],new['input_refs'])
        ledger.retry(a['request_id'],{'config':seal(self.root/'inputs',{'new':'version'})});self.assertIsNotNone(ledger.claim('b'))
    def test_provisional_configs_do_not_dedup_and_filter_is_enforced(self):
        ledger=self.ledger();a=self.enqueue(ledger,identity={'config_ref':'a','native':'v'});b=self.enqueue(ledger,'two',identity={'config_ref':'b','native':'v'})
        self.assertNotEqual(a['request_id'],b['request_id']);self.assertIsNone(ledger.claim('w',request_ids=[]));self.assertEqual(ledger.claim('w',request_ids=[b['request_id']])['request_id'],b['request_id'])
    def test_promotion_reference_mismatch_rejected_without_wake(self):
        ledger=self.ledger();a=self.enqueue(ledger);lease=ledger.claim('w');refs=self.promotion();refs['catalog_ref']=seal(self.root/'outputs',{'other':'catalog'})
        with self.assertRaises(ValueError):ledger.complete(a['request_id'],lease['lease_token'],refs)
        self.assertEqual(ledger.pending_wakes(),[])
    def test_defer_preserves_input_waits_then_reclaims_with_fenced_old_token(self):
        ledger=self.ledger();request=self.enqueue(ledger);lease=ledger.claim('first')
        evidence=seal(self.root/'outputs',{'status':'pending','checkpoint':'unchanged'})
        ledger.defer(request['request_id'],lease['lease_token'],'recoverable',evidence_ref=evidence,retry_after_seconds=20)
        reopened=self.ledger();row=reopened.list_requests(statuses=('pending',))[0]
        self.assertEqual(row['not_before'],30.);self.assertEqual(row['input_refs'],request['input_refs']);self.assertIsNone(row['lease_token'])
        self.assertIsNone(reopened.claim('second'));self.now=29.99;self.assertIsNone(reopened.claim('second'))
        with self.assertRaises(ValueError):reopened.renew(request['request_id'],lease['lease_token'])
        self.now=30.;next_lease=reopened.claim('second');self.assertEqual(next_lease['input_refs'],request['input_refs']);self.assertEqual(next_lease['attempt'],2)
        with self.assertRaises(ValueError):reopened.defer(request['request_id'],lease['lease_token'],'stale')
    def test_existing_ledger_schema_migrates_without_changing_request(self):
        ledger=self.ledger();request=self.enqueue(ledger)
        with self.store.transaction(write=True) as db:db.execute('ALTER TABLE calibration_requests DROP COLUMN not_before')
        reopened=self.ledger();row=reopened.list_requests()[0]
        self.assertEqual(row['request_id'],request['request_id']);self.assertEqual(row['input_refs'],request['input_refs']);self.assertEqual(row['not_before'],0)
        self.assertIsNotNone(reopened.claim('migrated'))
