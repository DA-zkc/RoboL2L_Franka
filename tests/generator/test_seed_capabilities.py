"""Seed permissions come from actual source construction, not checker poses."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from task_proposer.artifacts import file_ref


class SourceSeedCapabilityTests(unittest.TestCase):
    def asset(self, root, body='<body name="main"><freejoint name="joint0"/><geom type="box" size=".02 .02 .02"/></body>'):
        path=root/'source.xml'
        path.write_text('<mujoco><compiler angle="radian"/><worldbody><body name="asset_envelope">'+body+'</body></worldbody></mujoco>')
        ref=file_ref(path)
        return dict(factory='serialized_mjcf', native_kind='object', procedural_xml=ref,
                    source_hashes={ref['path']:ref['sha256']},
                    native_binding=dict(body='{entity}_main',joints=['{entity}_joint0'],sites=[],geoms=[]))

    def test_annotation_does_not_promote_historical_empty_control_into_asset_limit(self):
        from task_generator.source_catalog import annotate_source_record
        from tests.generator.test_catalog_projection import actual
        native,_,_=actual()
        config=json.loads(Path('tests/fixtures/catalog_projection/source-cube-config.json').read_text())
        config['definition']['initialization']['allowed_vary']=[]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);mid=config['asset_bindings'][0]['manifest_id']
            native['assets'][mid].update(self.asset(root))
            native['asset_roots']=[str(root)]
            before=copy.deepcopy((native,config))
            result=annotate_source_record(native,config)
            semantic=next(iter(result['annotations']['assets'].values()))['semantics']
            self.assertEqual(semantic['allowed_vary'],['object_xy','object_yaw'])
            self.assertEqual(semantic['historical_control_allowed_vary'],[])
            self.assertEqual(semantic['seed_capability']['pose_status'],'supported')
            self.assertIn('seed-capabilities-v1',result['annotations']['revision'])
            self.assertEqual((native,config),before)
            self.assertEqual(result['reference_config']['definition']['initialization']['allowed_vary'],[])

    def test_seed_pose_capability_requires_actual_unique_bound_free_root(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            result=source_seed_capability(asset,source_roots=[root])
            self.assertEqual(result['allowed_vary'],['object_xy','object_yaw'])
            self.assertEqual(result['pose_status'],'supported')
            self.assertTrue(result['source_refs'])
            self.assertEqual(result['root_joint_names'],['joint0'])
            for body in ('<body name="main"><joint name="joint0" type="hinge"/></body>',
                         '<body name="outer"><joint name="outer_joint"/><body name="main"><freejoint name="joint0"/></body></body>',
                         '<body name="main"><freejoint name="joint0"/><freejoint name="joint1"/></body>'):
                with self.subTest(body=body):
                    candidate=self.asset(root,body)
                    self.assertNotIn('object_xy',source_seed_capability(candidate,source_roots=[root])['allowed_vary'])

    def test_fixed_and_preassembled_sources_do_not_inherit_free_object_permissions(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            for change in (dict(native_kind='fixture'),dict(preassembled_evidence={'source':'fixed source record'})):
                with self.subTest(change=change):
                    result=source_seed_capability(dict(asset,**change),source_roots=[root])
                    self.assertNotIn('object_xy',result['allowed_vary'])
                    self.assertNotEqual(result['pose_status'],'supported')

    def test_missing_source_is_unknown_and_tampered_source_is_rejected(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root);path=root/'source.xml'
            path.unlink()
            result=source_seed_capability(asset,source_roots=[root])
            self.assertEqual(result['pose_status'],'unknown')
            self.assertIn('unavailable',result['pose_reason'])
            path.write_text('<mujoco/>')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                source_seed_capability(asset,source_roots=[root])

    def test_bound_root_must_be_the_subtree_the_serialized_importer_reads(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            path=root/'source.xml'
            path.write_text('<mujoco><worldbody><body name="main"><freejoint name="joint0"/></body></worldbody></mujoco>')
            asset['procedural_xml']=file_ref(path);asset['source_hashes']={str(path):file_ref(path)['sha256']}
            result=source_seed_capability(asset,source_roots=[root])
            self.assertEqual(result['pose_status'],'unknown')
            self.assertNotIn('object_xy',result['allowed_vary'])
            self.assertIn('importer_subtree',result['pose_reason'])

    def test_active_scalar_coupling_does_not_claim_independent_joint_sampling(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root,'<body name="main"><joint name="joint0" type="hinge" limited="true" range="0 1"/></body>')
            path=root/'source.xml';path.write_text(path.read_text().replace('</mujoco>','<equality><joint joint1="joint0"/></equality></mujoco>'))
            asset['procedural_xml']=file_ref(path);asset['source_hashes']={str(path):file_ref(path)['sha256']}
            asset['native_kind']='fixture'
            asset['scalar_joints']=[dict(joint_ref='{entity}_joint0',joint_type='hinge',axis=[0,0,1],limits=[0,1])]
            asset['evidence_source_joint_constraints']=dict(schema_version='source_joint_constraints_v1',source_xml=asset['procedural_xml'],
                joints=[dict(asset['scalar_joints'][0],qpos0=0)],equalities=[dict(active=True,joint1='{entity}_joint0',joint2='{entity}_joint0',polycoef=[0,1,0,0,0])])
            result=source_seed_capability(asset,source_roots=[root])
            self.assertNotIn('articulation_qpos',result['allowed_vary'])
            self.assertEqual(result['articulation_status'],'unsupported')
            self.assertIn('coupling',result['articulation_reason'])

    def test_complete_uncoupled_scalar_evidence_allows_only_articulation(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root,'<body name="main"><body name="door"><joint name="joint0" type="hinge" limited="true" axis="0 0 1" range="0 1"/></body></body>')
            asset['native_kind']='fixture'
            joint=dict(joint_ref='{entity}_joint0',joint_type='hinge',axis=[0,0,1],limits=[0,1])
            asset['scalar_joints']=[joint]
            asset['evidence_source_joint_constraints']=dict(schema_version='source_joint_constraints_v1',source_xml=asset['procedural_xml'],joints=[dict(joint,qpos0=0)],equalities=[])
            result=source_seed_capability(asset,source_roots=[root])
            self.assertEqual(result['allowed_vary'],['articulation_qpos'])
            self.assertEqual(result['articulation_status'],'supported')

    def test_included_root_and_dependency_hash_are_checked(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            fragment=root/'part.xml'
            fragment.write_text('<mujocoinclude><asset><material name="source_material" rgba="1 1 1 1"/></asset></mujocoinclude>')
            main=root/'source.xml';main.write_text(main.read_text().replace('<worldbody>','<include file="part.xml"/><worldbody>'))
            asset['procedural_xml']=file_ref(main)
            asset['source_hashes']={str(main):file_ref(main)['sha256'],str(fragment):file_ref(fragment)['sha256']}
            self.assertEqual(source_seed_capability(asset,source_roots=[root])['allowed_vary'],['object_xy','object_yaw'])
            fragment.write_text('<mujocoinclude/>')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):source_seed_capability(asset,source_roots=[root])

    def test_body_attachment_does_not_claim_unconstrained_free_pose(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            path=root/'source.xml';path.write_text(path.read_text().replace('</mujoco>','<equality><weld body1="main"/></equality></mujoco>'))
            asset['procedural_xml']=file_ref(path);asset['source_hashes']={str(path):file_ref(path)['sha256']}
            result=source_seed_capability(asset,source_roots=[root])
            self.assertNotIn('object_xy',result['allowed_vary'])
            self.assertEqual(result['pose_status'],'unknown')
            self.assertIn('attachment',result['pose_reason'])

    def test_raw_active_joint_equality_cannot_be_omitted_from_scalar_evidence(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root,'<body name="main"><joint name="joint0" type="hinge" limited="true" axis="0 0 1" range="0 1"/></body>')
            path=root/'source.xml';path.write_text(path.read_text().replace('</mujoco>','<equality><joint joint1="joint0"/></equality></mujoco>'))
            asset['procedural_xml']=file_ref(path);asset['source_hashes']={str(path):file_ref(path)['sha256']}
            joint=dict(joint_ref='{entity}_joint0',joint_type='hinge',axis=[0,0,1],limits=[0,1])
            asset.update(native_kind='fixture',scalar_joints=[joint],evidence_source_joint_constraints=dict(schema_version='source_joint_constraints_v1',source_xml=asset['procedural_xml'],joints=[dict(joint,qpos0=0)],equalities=[]))
            result=source_seed_capability(asset,source_roots=[root])
            self.assertNotIn('articulation_qpos',result['allowed_vary'])
            self.assertEqual(result['articulation_status'],'unsupported')

    def test_scalar_measurement_must_also_match_explicit_xml_axis_and_limits(self):
        from task_generator.seed_capabilities import source_seed_capability
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root,'<body name="main"><joint name="joint0" type="hinge" limited="true" axis="0 1 0" range="0 2"/></body>')
            joint=dict(joint_ref='{entity}_joint0',joint_type='hinge',axis=[0,0,1],limits=[0,1])
            asset.update(native_kind='fixture',scalar_joints=[joint],evidence_source_joint_constraints=dict(schema_version='source_joint_constraints_v1',source_xml=asset['procedural_xml'],joints=[dict(joint,qpos0=0)],equalities=[]))
            result=source_seed_capability(asset,source_roots=[root])
            self.assertNotIn('articulation_qpos',result['allowed_vary'])
            self.assertEqual(result['articulation_status'],'unknown')
            self.assertIn('xml',result['articulation_reason'])

    def test_migration_conflict_cannot_publish_or_silently_revoke_old_permissions(self):
        from task_generator.seed_capabilities import migrate_source_seed_capabilities
        from task_generator.catalog_projection import record_sha256
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root,'<body name="main"><joint name="joint0" type="hinge" limited="true" axis="0 0 1" range="0 1"/></body>')
            path=root/'source.xml';path.write_text(path.read_text().replace('</mujoco>','<equality><joint joint1="joint0"/></equality></mujoco>'))
            asset['procedural_xml']=file_ref(path);asset['source_hashes']={str(path):file_ref(path)['sha256']}
            joint=dict(joint_ref='{entity}_joint0',joint_type='hinge',axis=[0,0,1],limits=[0,1])
            asset.update(native_kind='fixture',scalar_joints=[joint],evidence_source_joint_constraints=dict(schema_version='source_joint_constraints_v1',source_xml=asset['procedural_xml'],joints=[dict(joint,qpos0=0)],equalities=[dict(active=True)]))
            annotation=dict(native_sha256=record_sha256(asset),semantics=dict(allowed_vary=['articulation_qpos'],orientation_scope='historical_source_control_initialization_reference_not_a_hard_domain',physical_definition_ref='physical'))
            native=dict(assets={'a':asset},profiles={},structures={},asset_roots=[str(root)])
            annotations=dict(revision='old',assets={'a':annotation},profiles={})
            before=copy.deepcopy((native,annotations))
            result=migrate_source_seed_capabilities(native,annotations)
            self.assertEqual(result.get('status'),'capability_conflict')
            self.assertIsNone(result['annotations'])
            self.assertEqual(result['diagnostics'][0]['conflicting_allowed_vary'],['articulation_qpos'])
            self.assertEqual((native,annotations),before)

    def test_metadata_migration_is_versioned_and_does_not_clear_unknown_permissions(self):
        from task_generator.seed_capabilities import migrate_source_seed_capabilities
        from task_generator.catalog_projection import record_sha256
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);asset=self.asset(root)
            semantic=dict(native_sha256=record_sha256(asset),semantics=dict(allowed_vary=[],orientation_scope='historical_source_control_initialization_reference_not_a_hard_domain',physical_definition_ref='physical'))
            other=copy.deepcopy(semantic);other['semantics']['allowed_vary']=['object_xy'];other['semantics'].pop('orientation_scope')
            native=dict(assets={'free':asset,'existing':copy.deepcopy(asset)},profiles={'init':dict(domain_certificate=dict(max_translation_m=.05,max_rotation_deg=15))},structures={},asset_roots=[str(root)])
            annotations=dict(revision='original',assets={'free':semantic,'existing':other},profiles={},structures={})
            before=copy.deepcopy((native,annotations))
            result=migrate_source_seed_capabilities(native,annotations)
            self.assertNotEqual(result['annotations']['revision'],'original')
            self.assertEqual(result['annotations']['assets']['free']['semantics']['allowed_vary'],['object_xy','object_yaw'])
            self.assertEqual(result['annotations']['assets']['existing'],other)
            self.assertEqual((native,annotations),before)
            published=result['annotations']
            (root/'source.xml').unlink()
            reopened=migrate_source_seed_capabilities(native,published)
            self.assertEqual(reopened['annotations']['assets']['free']['semantics']['seed_capability'],published['assets']['free']['semantics']['seed_capability'])
            unknown=copy.deepcopy(annotations);unknown['assets']['free']['semantics']['allowed_vary']=['object_xy']
            result=migrate_source_seed_capabilities(native,unknown)
            self.assertEqual(result['annotations']['assets']['free']['semantics']['allowed_vary'],['object_xy'])
            self.assertEqual(result['diagnostics'][0]['status'],'unknown')
