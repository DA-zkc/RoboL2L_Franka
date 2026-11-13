import copy
import unittest


class CatalogRebindTests(unittest.TestCase):
    def fixture(self):
        native=dict(assets={'old':{'asset_ref':'asset:old','source_refs':['source:same']}},profiles={'runtime':{'value':1},'goal:bound':{'distance':.1}},structures={'structure:bound':{'profile_ref':'goal:bound','source_refs':['source:same']}})
        active=dict(assets={'canonical':{'asset_ref':'asset:new','source_refs':['source:same']},'extra':{'asset_ref':'asset:extra','source_refs':['source:extra']}},profiles={'runtime':{'value':1}},structures={})
        annotations=dict(schema_version='native_semantic_annotations_v1',revision='old',source_refs=['source:same'],assets={},profiles={'goal:bound':dict(native_kind='profile',native_ref='goal:bound',native_sha256='oldhash',profile={'id':'goal:bound'})},structures={'structure:bound':dict(native_sha256='oldhash',structure={'profile_ref':'goal:bound'})})
        aa=dict(schema_version='native_semantic_annotations_v1',revision='active',source_refs=['source:same'],assets={'canonical':{'native_sha256':'newhash'}},profiles={},structures={})
        config=dict(asset_bindings=[dict(entity='object',manifest_id='old',asset_ref='asset:old')],definition={'entities':[{'id':'object','asset_ref':'asset:old'}],'references':[{'structure_id':'structure:bound'}],'goal':{'conditions':[{'profile_ref':'goal:bound'}]}},runtime_profile='runtime',initialization_parameters=[{'position_m':[0.,0.,.2]}])
        return native,annotations,active,aa,{'case':config}

    def test_canonical_assets_and_required_matrix_overlay_preserve_physics_and_active_records(self):
        from task_generator.catalog_rebind import rebind_compatible_configs
        from task_generator.catalog_projection import record_sha256
        old,ann,active,aa,configs=self.fixture();before=copy.deepcopy((old,ann,active,aa,configs))
        out=rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})
        self.assertEqual(out['catalog']['assets'],active['assets'])
        self.assertEqual(out['configs']['case']['asset_bindings'][0]['manifest_id'],'canonical')
        self.assertEqual(out['configs']['case']['definition']['entities'][0]['asset_ref'],'asset:new')
        self.assertEqual(out['configs']['case']['initialization_parameters'],configs['case']['initialization_parameters'])
        self.assertEqual(out['catalog']['profiles']['goal:bound'],old['profiles']['goal:bound'])
        self.assertIn('structure:bound',out['catalog']['structures'])
        self.assertEqual(out['annotations']['profiles']['goal:bound']['native_sha256'],record_sha256(out['catalog']['profiles']['goal:bound']))
        self.assertEqual((old,ann,active,aa,configs),before)

    def test_missing_asset_cannot_be_reintroduced_and_conflict_gets_explicit_matrix_overlay(self):
        from task_generator.catalog_rebind import rebind_compatible_configs
        old,ann,active,aa,configs=self.fixture()
        with self.assertRaisesRegex(ValueError,'active asset'):
            rebind_compatible_configs(configs,old,ann,active,aa,{})
        active['profiles']['goal:bound']={'distance':.9}
        out=rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})
        self.assertEqual(out['catalog']['profiles']['goal:bound'],{'distance':.9})
        ref=out['configs']['case']['definition']['goal']['conditions'][0]['profile_ref']
        self.assertNotEqual(ref,'goal:bound')
        self.assertEqual(out['catalog']['profiles'][ref],{'distance':.1})

    def capability_fixture(self,directory,*,different=False):
        from pathlib import Path
        from task_proposer.artifacts import file_ref
        from task_generator.catalog_projection import record_sha256
        old,ann,active,aa,configs=self.fixture()
        old['asset_roots']=[str(Path(directory).resolve())];active['asset_roots']=[str(Path(directory).resolve())]
        for side,asset,filename,size in [('source',old['assets']['old'],'source.xml','.02'),('active',active['assets']['canonical'],'active.xml','.03' if different else '.02')]:
            path=Path(directory)/filename;path.write_text('<mujoco><worldbody><body name="main"><joint name="joint0" type="free"/><geom name="g0" type="box" size="'+size+' .02 .02"/></body></worldbody></mujoco>')
            asset.update(factory='serialized_mjcf',source_factory='source.Box',units='m_kg_s',native_kind='object',native_binding=dict(body='{entity}_main',joints=['{entity}_joint0'],sites=[],geoms=['{entity}_g0']),procedural_xml=file_ref(path),adapter_modifications=[])
        ann['assets']['old']=dict(native_sha256=record_sha256(old['assets']['old']),semantics=dict(affordances=['source:stackable'],source_ref='source:actual-stack'))
        aa['assets']['canonical'].update(native_sha256=record_sha256(active['assets']['canonical']),semantics=dict(affordances=['source:rigid_pushable'],source_ref='source:actual-push'))
        return old,ann,active,aa,configs

    def test_explicit_alias_preserves_both_source_capabilities_only_for_equal_actual_content(self):
        import tempfile
        from task_generator.catalog_rebind import rebind_compatible_configs
        with tempfile.TemporaryDirectory() as d:
            old,ann,active,aa,configs=self.capability_fixture(d);before=copy.deepcopy((old,ann,active,aa))
            result=rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})
            semantic=result['annotations']['assets']['canonical']['semantics']
            self.assertEqual(set(semantic['affordances']),{'source:stackable','source:rigid_pushable'})
            provenance=semantic['affordance_sources']['source:stackable']
            self.assertEqual(provenance[0]['source_manifest'],'old')
            self.assertEqual(provenance[0]['source_ref'],'source:actual-stack')
            self.assertFalse(provenance[0]['qualification_reused'])
            self.assertEqual(result['catalog']['assets'],active['assets'])
            self.assertEqual((old,ann,active,aa),before)

    def test_explicit_alias_with_changed_geometry_cannot_transfer_a_capability(self):
        import tempfile
        from task_generator.catalog_rebind import rebind_compatible_configs
        with tempfile.TemporaryDirectory() as d:
            old,ann,active,aa,configs=self.capability_fixture(d,different=True)
            with self.assertRaisesRegex(ValueError,'physical.*capabilit'):
                rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})

    def test_stale_annotation_and_changed_actual_native_binding_cannot_transfer_claims(self):
        import tempfile
        from task_generator.catalog_rebind import rebind_compatible_configs
        for fault in ('annotation','binding'):
            with self.subTest(fault=fault),tempfile.TemporaryDirectory() as d:
                old,ann,active,aa,configs=self.capability_fixture(d)
                if fault=='annotation':ann['assets']['old']['native_sha256']='0'*64
                else:active['assets']['canonical']['native_binding']['geoms']=['{entity}_different_geom']
                with self.assertRaisesRegex(ValueError,'source capability claim|physical mismatch'):
                    rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})

    def test_shared_sibling_dependencies_use_declared_catalog_roots_and_reject_unlisted_roots(self):
        import tempfile
        from pathlib import Path
        from task_proposer.artifacts import file_ref
        from task_generator.catalog_projection import record_sha256
        from task_generator.catalog_rebind import rebind_compatible_configs
        with tempfile.TemporaryDirectory() as d:
            old,ann,active,aa,configs=self.capability_fixture(d);root=Path(d)
            shared=root/'shared';shared.mkdir();(shared/'texture.png').write_bytes(b'actual shared source texture bytes')
            for catalog,mid,folder in [(old,'old','source'),(active,'canonical','active')]:
                directory=root/folder;directory.mkdir();path=directory/'model.xml'
                path.write_text('<mujoco><asset><texture name="same" file="../shared/texture.png"/></asset><worldbody><body name="main"><joint name="joint0" type="free"/><geom name="g0" type="box" size=".02 .02 .02"/></body></worldbody></mujoco>')
                catalog['assets'][mid]['procedural_xml']=file_ref(path);catalog['asset_roots']=[str(directory),str(shared)]
            ann['assets']['old']['native_sha256']=record_sha256(old['assets']['old'])
            aa['assets']['canonical']['native_sha256']=record_sha256(active['assets']['canonical'])
            result=rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})
            self.assertIn('source:stackable',result['annotations']['assets']['canonical']['semantics']['affordances'])
            old['asset_roots']=[str(root/'source')]
            with self.assertRaisesRegex(ValueError,'outside declared source roots'):
                rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})

    def test_same_manifest_capability_does_not_require_an_unrelated_serialized_proof_format(self):
        from task_generator.catalog_rebind import rebind_compatible_configs
        from task_generator.catalog_projection import record_sha256
        old,ann,active,aa,configs=self.fixture()
        old['assets']={'canonical':copy.deepcopy(active['assets']['canonical'])}
        for row in configs['case']['asset_bindings']:row.update(manifest_id='canonical',asset_ref='asset:new')
        configs['case']['definition']['entities'][0]['asset_ref']='asset:new'
        ann['assets']['canonical']=dict(native_sha256=record_sha256(old['assets']['canonical']),semantics=dict(affordances=['source:stackable'],source_ref='source:actual-stack'))
        aa['assets']['canonical']['semantics']=dict(affordances=['source:rigid_pushable'],source_ref='source:actual-push')
        result=rebind_compatible_configs(configs,old,ann,active,aa,{})
        self.assertEqual(set(result['annotations']['assets']['canonical']['semantics']['affordances']),{'source:stackable','source:rigid_pushable'})

    def test_preexisting_suspended_annotation_is_preserved_without_resurrecting_native_record(self):
        from task_generator.catalog_rebind import rebind_compatible_configs
        old,ann,active,aa,configs=self.fixture()
        aa['structures']['suspended']={'native_sha256':'historical','structure':{'id':'suspended'}}
        out=rebind_compatible_configs(configs,old,ann,active,aa,{'old':'canonical'})
        self.assertNotIn('suspended',out['catalog']['structures'])
        self.assertEqual(out['annotations']['structures']['suspended'],aa['structures']['suspended'])
