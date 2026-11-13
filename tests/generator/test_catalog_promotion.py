import copy,json,unittest
from pathlib import Path
from task_generator.promotion import scope_signature,production_scope_applies,promote_calibrated_catalog,configuration_scope
class CatalogPromotionScopeTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[2]/'catalogs/unified'
        self.catalog=json.loads((root/'native-catalog-v1.json').read_text());self.config=json.loads((root/'reference-configs/F04.json').read_text())
    def test_scope_is_source_tuple_and_operations_not_a_reference_layout_cap(self):
        digest=scope_signature(self.config,self.catalog);self.catalog['production_scope_bindings']=[{'signature_sha256':digest,'capabilities':configuration_scope(self.config,self.catalog)}]
        changed=copy.deepcopy(self.config);changed['initialization_parameters'][0]['position_m'][0]+=.2
        self.assertTrue(production_scope_applies(changed,self.catalog))
        changed['definition']['goal']['conditions'].pop()
        self.assertTrue(production_scope_applies(changed,self.catalog))
        changed['definition']['goal']['conditions'][0]['predicate']='threaded'
        self.assertFalse(production_scope_applies(changed,self.catalog))
    def test_calibration_flags_do_not_change_scope_but_checker_thresholds_do(self):
        before=scope_signature(self.config,self.catalog)
        for row in self.catalog['profiles'].values():row.update(enabled=True,calibration_status='calibrated',calibration_refs=[{'path':'unused','sha256':'0'*64}])
        self.assertEqual(scope_signature(self.config,self.catalog),before)
        ref=self.config['definition']['goal']['conditions'][0]['profile_ref'];self.catalog['profiles'][ref]['stable_duration_s']=99
        self.assertNotEqual(scope_signature(self.config,self.catalog),before)
    def test_legacy_unscoped_receipt_cannot_enable_new_catalog(self):
        import tempfile
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();catalog=seal(root,self.catalog);annotations=seal(root,{});profile=seal(root,{'id':'old-F01'});calibration=seal(root,{'status':'pass'})
            with self.assertRaisesRegex(ValueError,'source-scoped common native'):
                promote_calibrated_catalog(catalog,annotations,profile,calibration,{},root,root/'production')
            self.assertFalse((root/'production').exists())
    def test_promotion_orchestration_keeps_uncovered_rows_pending(self):
        # Explicit offline dependency stubs test orchestration only, not calibration.
        import tempfile
        from unittest.mock import patch
        from task_proposer.artifacts import seal,read_ref
        from task_generator.config import resolve_bindings
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();n=self.catalog;c=self.config
            annotations=json.loads((Path(__file__).resolve().parents[2]/'catalogs/unified/annotations-v1.json').read_text())
            resolved=resolve_bindings(c,n,mode='calibration');runtime={'python_sha256':'python','code_manifest':{'sha256':'code'},'sdk_lock':{'sha256':'sdk'},'helper_script':{'sha256':'helper'},'child_script':{'sha256':'child'}}
            runtime_ref=seal(root,runtime);config_ref=seal(root,c);descriptor=seal(root/'native-task',resolved)
            # Descriptor identification follows the real build filename convention.
            target=root/'native-task.json';target.write_text(json.dumps(resolved));from task_proposer.artifacts import file_ref
            build=seal(root,dict(config=config_ref,runtime_lock=seal(root,{'proof_native_compile_runtime':runtime_ref}),native_files=[file_ref(target)]))
            profile=seal(root,dict(id=c['verification_profile'],oracle_protocol='necessary_local_v1',calibration_scope=dict(asset_hashes=sorted({sha for a in resolved['assets'] for sha in a['source_hashes'].values()}),controller_hash='controller',scale_intervals={a['entity']:[1,1] for a in resolved['assets']})))
            record=dict(profile_ref=c['verification_profile'],profile_sha256=profile['sha256'],good_cases=[{}],global_cases=[dict(config=config_ref,build_manifest=build)],bad_cases=[{}],evidence_registry={},status='pass')
            receipt=seal(root,record)
            with patch('task_generator.calibration.assemble_calibration',return_value=record),patch('task_generator.native_worker.verify_runtime',return_value=runtime),patch('task_generator.qualification.verify_build_tree',side_effect=lambda ref,root:read_ref(ref)):
                result=promote_calibrated_catalog(seal(root,n),seal(root,annotations),profile,receipt,runtime_ref,root,root/'production')
            promoted=read_ref(result['catalog_ref']);used={b['manifest_id'] for b in c['asset_bindings']}
            self.assertTrue(all(promoted['assets'][mid]['status']=='enabled' for mid in used))
            other=next(mid for mid in n['assets'] if mid not in used and n['assets'][mid].get('calibration_status')=='pending')
            self.assertEqual(promoted['assets'][other]['calibration_status'],'pending')
            self.assertTrue(production_scope_applies(c,promoted));self.assertEqual(n,self.catalog)

    def test_same_source_entity_rename_and_repeated_targets_keep_scope(self):
        from task_generator.reference_variants import compose_reference_configs
        root=Path(__file__).resolve().parents[2]/'catalogs/unified'
        annotations=json.loads((root/'annotations-v1.json').read_text())
        one=compose_reference_configs([self.config],self.catalog,annotations,task_id='one',translations=[[0,0,0]])
        two=compose_reference_configs([self.config,self.config],self.catalog,annotations,task_id='two',translations=[[0,-.2,0],[0,.2,0]])
        self.assertEqual(scope_signature(one['config'],one['native_catalog']),scope_signature(two['config'],two['native_catalog']))

    def test_source_scale_scope_preserves_all_instance_scales(self):
        from task_generator.promotion import calibration_scales
        assets=[dict(entity='a',asset_ref='source',scale=1),dict(entity='b',asset_ref='source',scale=1),dict(entity='c',asset_ref='source',scale=1.2)]
        self.assertEqual(calibration_scales(assets,{'scale_intervals':{'source':[1,1.2]}}),{'source':[1.,1.2]})
        self.assertEqual(calibration_scales(assets,{'scale_intervals':{'a':[1,1],'b':[1,1],'c':[1.2,1.2]}}),{'a':1.,'b':1.,'c':1.2})
