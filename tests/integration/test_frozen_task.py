"""Adversarial offline bundle validation; these fixtures prove no physical task."""
import json
import tempfile
import unittest
from pathlib import Path
from tests.generator.test_frozen_delivery import bundle
from task_generator.freeze import freeze_task
from task_proposer.artifacts import read_ref,seal
from task_proposer.identity import canonical


class QualificationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()

    def test_calibration_only_native_bundle_is_never_ready(self):
        store,k=bundle(self.root,calibration_only=True)
        with self.assertRaisesRegex(ValueError,'calibration-only'):freeze_task(store,**k)

    def test_descriptor_without_native_export_is_never_ready(self):
        store,k=bundle(self.root,export_native=False)
        with self.assertRaisesRegex(ValueError,'MJCF export missing'):freeze_task(store,**k)

    def test_frozen_plugin_source_drift_is_rejected(self):
        store,k=bundle(self.root);frozen=freeze_task(store,**k)
        q=read_ref(k['qualification']);source=Path(q['plugin_manifest']['path']).parent/'task_generator/__init__.py'
        source.write_text('# changed after qualification')
        with self.assertRaisesRegex(ValueError,'source hash changed'):frozen.revalidate()

    def test_calibration_good_case_labels_must_match_actual_report(self):
        store,k=bundle(self.root);q=read_ref(k['qualification']);cal=read_ref(q['calibration'])
        cal['good_cases'][0]['task_id']='invented';q['calibration']=seal(self.root,cal);k['qualification']=seal(self.root,q)
        with self.assertRaisesRegex(ValueError,'calibration'):freeze_task(store,**k)

    def test_unqualified_candidate_report_cannot_be_retained(self):
        store,k=bundle(self.root);q=read_ref(k['qualification']);q['seed_reports']=q['seed_reports'][:-1]
        k['qualification']=seal(self.root,q)
        with self.assertRaisesRegex(ValueError,'qualification absent'):freeze_task(store,**k)

    def test_uniform_selection_cannot_be_replaced_with_first_fifteen(self):
        store,k=bundle(self.root)
        with store.transaction(write=True) as db:
            first=[r[0] for r in db.execute('SELECT seed FROM seed_checks ORDER BY seed LIMIT 15')]
            db.execute('UPDATE seed_samplers SET selected=?',(canonical(first),))
        # Supply matching seed evidence IDs so uniformity, rather than a missing
        # native capture, is the first rejected requirement.
        evidence=k['seed_evidence'];by_seed={e['seed']:e for e in evidence}
        for seed in first:
            if seed not in by_seed:
                by_seed[seed]=dict(seed=seed,initial_state=evidence[0]['initial_state'],reopen_evidence=evidence[0]['reopen_evidence'])
        k['seed_evidence']=[by_seed[s] for s in first]
        with self.assertRaisesRegex(ValueError,'uniform'):freeze_task(store,**k)

    def test_unresolved_evidence_id_is_never_pass(self):
        store,k=bundle(self.root);q=read_ref(k['qualification']);q['evidence_registry'].pop('fixture')
        k['qualification']=seal(self.root,q)
        with self.assertRaisesRegex(ValueError,'unresolved'):freeze_task(store,**k)

    def test_native_fidelity_status_without_complete_comparison_is_rejected(self):
        store,k=bundle(self.root);q=read_ref(k['qualification']);comparison=read_ref(q['native_model_comparison'])
        comparison['checks']=comparison['checks'][:-1];q['native_model_comparison']=seal(self.root,comparison)
        k['qualification']=seal(self.root,q)
        with self.assertRaisesRegex(ValueError,'fields'):freeze_task(store,**k)

    def test_renamed_single_physical_config_cannot_fake_calibration_variation(self):
        store,k=bundle(self.root,distinct_calibration=False)
        with self.assertRaisesRegex(ValueError,'distinct physical'):freeze_task(store,**k)
