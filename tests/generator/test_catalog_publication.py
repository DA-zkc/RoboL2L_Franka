"""Explicit source versions become a new catalog, never rewritten old tasks."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from task_proposer.artifacts import seal,read_ref
from task_generator.catalog_projection import record_sha256
from tests.generator.test_catalog_projection import synthetic_ready_control


class CatalogPublicationTests(unittest.TestCase):
    def source_spec(self,root):
        n,a,task=synthetic_ready_control();old=task['goal']['conditions'][0]['profile_ref'];new=old+':source-version-test'
        source=copy.deepcopy(n);semantic=copy.deepcopy(a)
        source['profiles'][new]=dict(source['profiles'][old],explicit_relation='source-defined-new-relation')
        semantic['profiles'][new]=copy.deepcopy(semantic['profiles'][old]);row=semantic['profiles'][new]
        row.update(native_ref=new,native_sha256=record_sha256(source['profiles'][new]));row['profile']['id']=new
        sid=task['references'][0]['structure_id']
        n['structures'][sid]['native_goal_nodes']=[dict(id='test-op',predicate='lifted_held',subject_role='object',profile_ref=old,nested=dict(profile=old))]
        a['structures'][sid]['native_sha256']=record_sha256(n['structures'][sid])
        version=dict(previous_ref=old,previous_sha256=record_sha256(n['profiles'][old]),profile_ref=new,profile_sha256=record_sha256(source['profiles'][new]),native_catalog_ref=seal(root,source),annotations_ref=seal(root,semantic))
        basis=seal(root,dict(schema_version='unit_source_projection_v1',scope='synthetic source version UNIT evidence; no calibration'))
        evidence=seal(root,dict(schema_version='source_profile_version_evidence_v1',**version,source_projection_refs=[basis]))
        spec=dict(schema_version='source_catalog_release_spec_v1',native_catalog_ref=seal(root,n),annotations_ref=seal(root,a),source_profile_versions=[dict(version,evidence_ref=evidence)],migrate_seed_capabilities=False)
        return spec,n,a,old,new,sid

    def test_explicit_version_release_rebinds_all_templates_and_publishes_new_ids(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,n,a,old,new,sid=self.source_spec(root);before=copy.deepcopy((n,a,spec))
            release=prepare_catalog_release(spec,output=root/'release');native=read_ref(release['native_catalog_ref']);public=read_ref(release['annotations_ref']);receipt=read_ref(release['receipt_ref'])
            self.assertNotIn(old,native['profiles']);self.assertIn(new,native['profiles'])
            new_sid=receipt['structure_versions'][sid];self.assertNotEqual(new_sid,sid)
            self.assertNotIn(sid,native['structures']);self.assertIn(new_sid,native['structures'])
            self.assertEqual(native['structures'][new_sid]['native_goal_nodes'][0]['nested']['profile'],new)
            self.assertEqual(public['structures'][new_sid]['structure']['goal_template']['conditions'][0]['profile_ref'],new)
            self.assertEqual(public['structures'][new_sid]['structure']['structure_id'],new_sid)
            self.assertEqual(public['profiles'][new]['native_sha256'],record_sha256(native['profiles'][new]))
            self.assertTrue(receipt['requires_new_task_identity']);self.assertFalse(receipt['qualified'])
            self.assertEqual((n,a,spec),before)
            self.assertEqual(read_ref(spec['native_catalog_ref'])['profiles'][old],n['profiles'][old])

    def test_release_rejects_wrong_source_version_hash_before_writing_output(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,_,_,_,_,_=self.source_spec(root);spec['source_profile_versions'][0]['previous_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'source profile version'):
                prepare_catalog_release(spec,output=root/'release')
            self.assertFalse((root/'release').exists())

    def test_official_cli_prepares_an_immutable_release_without_starting_native_work(self):
        import subprocess,sys
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,_,_,_,new,_=self.source_spec(root);spec_ref=seal(root,spec)
            run=subprocess.run([sys.executable,'-m','task_generator','prepare-catalog','--spec',spec_ref['path'],'--out',str(root/'release')],capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            result=json.loads(run.stdout)
            self.assertEqual(result['status'],'prepared');self.assertFalse(result['qualified'])
            self.assertIn(new,read_ref(result['native_catalog_ref'])['profiles'])

    def test_release_cannot_bless_an_existing_stale_source_annotation(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,_,a,_,_,_=self.source_spec(root)
            a['assets'][next(iter(a['assets']))]['native_sha256']='0'*64
            spec['annotations_ref']=seal(root,a)
            with self.assertRaisesRegex(ValueError,'input catalog'):
                prepare_catalog_release(spec,output=root/'release')
            self.assertFalse((root/'release').exists())

    def test_release_rejects_unrelated_source_version_evidence(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,_,_,_,_,_=self.source_spec(root)
            spec['source_profile_versions'][0]['evidence_ref']=seal(root,dict(unrelated=True))
            with self.assertRaisesRegex(ValueError,'source profile evidence'):
                prepare_catalog_release(spec,output=root/'release')
            self.assertFalse((root/'release').exists())

    def test_source_version_reference_rewrite_cannot_change_asset_content(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,n,a,old,_,_=self.source_spec(root)
            mid=next(iter(n['assets']));n['assets'][mid]['source_version_note']=old
            a['assets'][mid]['native_sha256']=record_sha256(n['assets'][mid])
            for row in a['profiles'].values():
                if row['native_kind']=='asset' and row['native_ref']==mid:row['native_sha256']=record_sha256(n['assets'][mid])
            spec['native_catalog_ref']=seal(root,n);spec['annotations_ref']=seal(root,a)
            with self.assertRaisesRegex(ValueError,'asset content'):
                prepare_catalog_release(spec,output=root/'release')
            self.assertFalse((root/'release').exists())

    def test_release_preserves_dormant_annotation_siblings_without_native_rows(self):
        from task_generator.catalog_publication import prepare_catalog_release
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);spec,n,a,_,_,sid=self.source_spec(root)
            a['structures']['dormant-source-structure']=copy.deepcopy(a['structures'][sid])
            a['structures']['dormant-source-structure']['structure']['structure_id']='dormant-source-structure'
            a['assets']['dormant-source-asset']=copy.deepcopy(next(iter(a['assets'].values())))
            spec['annotations_ref']=seal(root,a)
            release=prepare_catalog_release(spec,output=root/'release');published=read_ref(release['annotations_ref'])
            self.assertEqual(published['structures']['dormant-source-structure'],a['structures']['dormant-source-structure'])
            self.assertEqual(published['assets']['dormant-source-asset'],a['assets']['dormant-source-asset'])
