import json
from pathlib import Path
import unittest
from task_generator.runtime_catalog import pending_runtime_catalog
from task_generator.catalog_projection import project_catalog
class RuntimeCatalogScopeTests(unittest.TestCase):
    def test_capability_source_evidence_is_closed_with_assets_and_rejects_tampering(self):
        import tempfile
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_generator.qualification import verify_tree
        from task_proposer.artifacts import file_ref,read_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();source=root/'source';source.mkdir();dest=root/'closed'
            (source/'model.xml').write_text('<mujoco><worldbody/></mujoco>')
            (source/'observation.txt').write_text('source capability evidence')
            (source/'proof.json').write_text(json.dumps(dict(active_xml=file_ref(source/'model.xml'),observation=file_ref(source/'observation.txt'))))
            model=file_ref(source/'model.xml');proof=file_ref(source/'proof.json')
            native=dict(assets={'a':dict(procedural_xml=model,source_hashes={model['path']:model['sha256']})},profiles={},structures={},asset_roots=[str(source)])
            annotations=dict(assets={'a':dict(native_sha256='pending',semantics=dict(affordance_sources={'stackable':[dict(proof=proof)]}))},profiles={},structures={},revision='test')
            result=stage_functional_source_closure(native,annotations,dest,source_roots=[source])
            staged=result['annotations']['assets']['a']['semantics']['affordance_sources']['stackable'][0]['proof']
            self.assertTrue(Path(staged['path']).is_relative_to(dest))
            payload=read_ref(staged)
            self.assertEqual(payload['active_xml'],result['native_catalog']['assets']['a']['procedural_xml'])
            self.assertEqual(read_ref(payload['observation'],json_value=False),b'source capability evidence')
            verify_tree(dict(native=result['native_catalog'],annotations=result['annotations']),dest)
            self.assertEqual(annotations['assets']['a']['semantics']['affordance_sources']['stackable'][0]['proof'],proof)
            (source/'proof.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                stage_functional_source_closure(native,annotations,root/'changed',source_roots=[source])

    def test_historical_qualification_does_not_transfer_but_functional_proof_remains(self):
        root=Path(__file__).resolve().parents[2]/'catalogs/unified'
        native=json.loads((root/'native-catalog-v1.json').read_text());semantic=json.loads((root/'annotations-v1.json').read_text())
        result=pending_runtime_catalog(native,semantic);n=result['native_catalog']
        self.assertTrue(result['historical_provenance']['records'])
        self.assertTrue(all(not row['enabled'] and row['calibration_status']=='pending' and row['calibration_refs']==[] for group in ('assets','profiles','structures') for row in n[group].values()))
        self.assertEqual(n['profiles']['goal:native/f03_released_candidate_v1']['geometry_certificate'],native['profiles']['goal:native/f03_released_candidate_v1']['geometry_certificate'])
        self.assertTrue(any('source-cavity-certificate' in ref['path'] for ref in result['required_functional_source_refs']))
        self.assertEqual(project_catalog(n,result['annotations'])['diagnostics'],[])
    def test_functional_closure_copies_nested_exact_bytes_and_rejects_missing_source(self):
        import tempfile,hashlib
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_proposer.artifacts import file_ref,read_ref
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir();dest=root/'closed'
            (source/'proof.txt').write_text('real geometry bytes')
            (source/'certificate.json').write_text(json.dumps({'geometry':file_ref(source/'proof.txt')}))
            n={'assets':{},'profiles':{'p':{'geometry_certificate':file_ref(source/'certificate.json')}},'structures':{},'asset_roots':[str(source)]}
            a={'assets':{},'profiles':{},'structures':{},'revision':'test'}
            result=stage_functional_source_closure(n,a,dest,source_roots=[source])
            ref=result['native_catalog']['profiles']['p']['geometry_certificate'];nested=read_ref(ref)['geometry']
            self.assertTrue(Path(nested['path']).is_relative_to(dest.resolve()));self.assertEqual(read_ref(nested,json_value=False),b'real geometry bytes')
            self.assertEqual(len(result['source_mapping']),2)
            (source/'proof.txt').write_text('changed bytes')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):stage_functional_source_closure(n,a,dest,source_roots=[source])
    def test_procedural_xml_relative_asset_closure_survives_relocation(self):
        import tempfile
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_proposer.artifacts import file_ref
        from runtime_plugins.tg_generated_env.procedural_asset import procedural_content_digest
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir();(source/'assets').mkdir()
            (source/'assets/mesh.stl').write_bytes(b'actual source mesh bytes')
            (source/'model.xml').write_text('<mujoco><asset><mesh name="m" file="assets/mesh.stl"/></asset></mujoco>')
            ref=file_ref(source/'model.xml')
            n={'assets':{'a':{'procedural_xml':ref,'source_hashes':{ref['path']:ref['sha256']}}},'profiles':{},'structures':{},'asset_roots':[str(source)]}
            a={'assets':{},'profiles':{},'structures':{},'revision':'test'}
            result=stage_functional_source_closure(n,a,Path(tmp)/'closed',source_roots=[source]);asset=result['native_catalog']['assets']['a']
            self.assertEqual(procedural_content_digest(source/'model.xml',source_roots=[source]),procedural_content_digest(asset['procedural_xml']['path'],source_roots=result['native_catalog']['asset_roots']))
            self.assertIn(asset['procedural_xml']['sha256'],asset['source_hashes'].values())
    def test_workspace_xml_closure_binds_includes_and_meshes_to_profile_evidence(self):
        import tempfile
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_proposer.artifacts import file_ref
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_source_closure
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';source.mkdir()
            (source/'shape.stl').write_bytes(b'actual source geometry')
            (source/'frame.xml').write_text('<mujoco><asset><mesh name="m" file="shape.stl"/></asset><worldbody><body name="fixed"/></worldbody></mujoco>')
            (source/'arena.xml').write_text('<mujoco><worldbody><geom name="floor" type="plane" size="3 3 .1"/></worldbody></mujoco>')
            frame=file_ref(source/'frame.xml');arena=file_ref(source/'arena.xml')
            workspace=dict(arena=dict(scene_xml=arena),robot_mount=dict(source_frame=dict(xml_ref=frame)),source_evidence=[frame,arena])
            n=dict(assets={},profiles={'p':{'native_workspace':workspace}},structures={},asset_roots=[str(source)])
            a=dict(assets={},profiles={},structures={},revision='test')
            result=stage_functional_source_closure(n,a,Path(tmp)/'closed',source_roots=[source])
            actual=result['native_catalog']['profiles']['p']['native_workspace']
            refs=validate_workspace_source_closure([actual['arena']['scene_xml'],actual['robot_mount']['source_frame']['xml_ref']],actual['source_evidence'])
            self.assertEqual(len(refs),3)
            self.assertTrue(all(Path(ref['path']).is_relative_to(Path(tmp)/'closed') for ref in refs))
    def test_workspace_evidence_include_keeps_the_main_document_asset_context(self):
        import tempfile
        from task_generator.runtime_catalog import stage_functional_source_closure
        from task_proposer.artifacts import file_ref,read_ref
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_source_closure
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'source';source.mkdir();(source/'parts').mkdir();(source/'geometry').mkdir()
            (source/'geometry/shape.stl').write_bytes(b'actual geometry bytes')
            (source/'parts/chain.xml').write_text('<mujocoinclude><compiler angle="radian"/><asset><mesh name="shape" file="shape.stl"/></asset><worldbody><body name="fixed"/></worldbody></mujocoinclude>')
            (source/'main.xml').write_text('<mujoco><compiler meshdir="geometry" texturedir="missing"/><include file="parts/chain.xml"/></mujoco>')
            (source/'arena.xml').write_text('<mujoco><worldbody><geom name="ground" type="plane" size="3 3 .1"/></worldbody></mujoco>')
            main=file_ref(source/'main.xml');chain=file_ref(source/'parts/chain.xml');arena=file_ref(source/'arena.xml')
            workspace=dict(arena=dict(scene_xml=arena),robot_mount=dict(source_frame=dict(xml_ref=main)),source_evidence=[main,chain,arena])
            n=dict(assets={},profiles={'p':{'native_workspace':workspace}},structures={},asset_roots=[str(source)])
            a=dict(assets={},profiles={},structures={},revision='test')
            result=stage_functional_source_closure(n,a,root/'closed',source_roots=[source]);actual=result['native_catalog']['profiles']['p']['native_workspace']
            refs=validate_workspace_source_closure([actual['robot_mount']['source_frame']['xml_ref']],actual['source_evidence'])
            self.assertEqual(len(refs),3)
            for ref in actual['source_evidence']:read_ref(ref,json_value=False)
            self.assertEqual(file_ref(source/'main.xml'),main);self.assertEqual(file_ref(source/'parts/chain.xml'),chain)
            # Equivalent data order must not make a child XML look like an
            # independent model with no effective main compiler directories.
            reordered=dict(source_evidence=[chain,main,arena],robot_mount=workspace['robot_mount'],arena=workspace['arena'])
            n['profiles']['p']['native_workspace']=reordered
            second=stage_functional_source_closure(n,a,root/'reverse-order',source_roots=[source])
            actual=second['native_catalog']['profiles']['p']['native_workspace']
            self.assertEqual(len(validate_workspace_source_closure([actual['robot_mount']['source_frame']['xml_ref']],actual['source_evidence'])),3)
