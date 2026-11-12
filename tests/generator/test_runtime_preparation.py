"""Source assembly contracts; mocked factories are not fresh native measurements."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from task_proposer.artifacts import file_ref,read_ref
ROOT=Path(__file__).resolve().parents[2]

class RuntimePreparationTests(unittest.TestCase):
    def test_existing_source_bundle_generates_all_cases_and_complete_backgrounds(self):
        from task_generator.runtime_preparation import assemble_source_matrix
        inventory=json.loads((ROOT/'catalogs/source-scenes-v2/inventory.json').read_text())
        region=json.loads((ROOT/'catalogs/public-source-regions-v1/source-scene.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);benchmark=base/'benchmark';benchmark.mkdir()
            for scene in [*inventory['scenes'].values(),region]:
                relative=scene['source_ref'].split('/bddl_files/',1)[1];path=benchmark/'bddl_files'/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(scene['source_text'])
            rows=inventory['assets']
            with patch('task_generator.source_scene.inspect_source_assets',side_effect=lambda categories:{c:copy.deepcopy(rows[c]) for c in categories}),patch('task_generator.source_scene.inspect_source_scene_poses',side_effect=lambda scene,assets:{r['name']:dict(rpy_rad=[0,0,0]) for r in scene['instances']}),patch('runtime_plugins.tg_generated_env.source_geometry.measure_source_envelope',side_effect=lambda asset,*args,**kwargs:copy.deepcopy(rows[asset['category']]['measured_source_envelope'])):
                result=assemble_source_matrix(ROOT,benchmark,base/'parent.xml',base/'assembled')
            matrix=read_ref(result['matrix_ref']);native=read_ref(matrix['native_catalog_ref'])
            self.assertEqual(len(matrix['cases']),26);self.assertEqual(len(native['assets']),32)
            cases={row['case_id']:read_ref(row['config_ref']) for row in matrix['cases']}
            for family in ('F02','F03'):
                self.assertEqual(len(cases[family+'-source-v1']['definition']['entities']),7)
                self.assertEqual(len(cases[family+'-composition-v1']['definition']['entities']),14)
            push=cases['F05-source-v1'];goal=push['definition']['goal']['conditions'][0]
            p=native['profiles'][goal['profile_ref']]
            self.assertIn('blue target region',push['definition']['instruction'])
            self.assertEqual(p['public_goal_visibility'],'ordinary_rgb_visible_region_and_instruction')
            annotations=read_ref(matrix['annotations_ref']);params=annotations['profiles'][goal['profile_ref']]['profile']['parameters']
            self.assertEqual(params['region_xy_lower_m'],p['region_xy_lower_m'])
            self.assertTrue(all(row['status']=='pending_calibration' for row in result['projection_checks']))

    def test_source_binding_uses_interest_and_refuses_ambiguous_source_names(self):
        from task_generator.runtime_preparation import core_instance_bindings
        config={'asset_bindings':[{'entity':'object','manifest_id':'m'}]};native={'assets':{'m':{'category':'bowl'}}}
        scene={'instances':[{'name':'b1','category':'bowl'},{'name':'b2','category':'bowl'}],'objects_of_interest':['b2']}
        self.assertEqual(core_instance_bindings(config,native,scene),{'b2':'object'})
        scene['objects_of_interest']=[]
        with self.assertRaisesRegex(ValueError,'unambiguous'):core_instance_bindings(config,native,scene)

    def test_source_closure_copies_bytes_and_rebinds_semantic_digests(self):
        from task_generator.runtime_preparation import close_source_catalog
        from task_generator.catalog_projection import record_sha256
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve();source=base/'source';source.mkdir();asset=source/'mesh.bin';asset.write_bytes(b'actual source bytes')
            native={'assets':{'m':{'source_hashes':{str(asset):file_ref(asset)['sha256']},'source_xml':str(asset),'measured_dimension':1.0}},'profiles':{},'structures':{},'runtime_lock':{'proof_old':{}},'asset_roots':[str(source)]}
            semantic={'assets':{'m':{'native_sha256':'old'}},'profiles':{},'structures':{},'revision':'source'}
            result=close_source_catalog(native,semantic,base/'closed',source_roots=[source])
            updated=result['native_catalog'];row=updated['assets']['m'];path=next(iter(row['source_hashes']))
            self.assertTrue(Path(path).is_relative_to(base/'closed'));self.assertEqual(Path(path).read_bytes(),asset.read_bytes())
            self.assertEqual(result['annotations']['assets']['m']['native_sha256'],record_sha256(row))
            self.assertFalse(row['enabled']);self.assertNotIn('proof_old',updated['runtime_lock'])
            from task_proposer.artifacts import seal
            serialized=read_ref(seal(base/'sealed',updated))
            self.assertEqual(result['annotations']['assets']['m']['native_sha256'],record_sha256(serialized['assets']['m']))

    def test_runtime_bindings_reuse_frozen_template_and_do_not_qualify(self):
        from task_generator.runtime_preparation import bind_calibration_runtimes
        from task_proposer.artifacts import seal
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();catalog=seal(root,{'asset_roots':[str(root)]});annotations=seal(root,{})
            matrix=seal(root,{'native_catalog_ref':catalog,'annotations_ref':annotations,'cases':[{'case_id':'a'},{'case_id':'b'}]})
            code=seal(root,{'code_sha256':'same'});template=seal(root,{'code_manifest':code,'catalog':catalog,'source_roots':[str(root)],'gpu':'0','egl_device_id':'0','mode':'calibration'})
            evaluation=seal(root,{'unseen_seeds':[20,21]});registration=seal(root,{'original_source':'fixture'})
            resources={'gpu7':{'gpu':'7','slots':4,'compile_runtime_ref':template},'gpu4':{'gpu':'4','slots':4,'compile_runtime_ref':template}}
            with patch('task_generator.native_worker.verify_runtime',side_effect=lambda ref,artifact_root:read_ref(ref)):
                ref=bind_calibration_runtimes(matrix,root,root/'bindings',resources,registration_closure=registration,evaluation_campaign=evaluation)
                full=seal(root,dict(read_ref(matrix),cases=[{'case_id':str(i)} for i in range(26)]))
                eight={f'gpu{i}':dict(gpu=str(i),slots=4,compile_runtime_ref=template) for i in range(8)}
                full_ref=bind_calibration_runtimes(full,root,root/'full-bindings',eight,registration_closure=registration,evaluation_campaign=evaluation)
                from collections import Counter
                counts=Counter(row['resource'] for row in read_ref(full_ref)['cases'].values())
                self.assertEqual(set(counts),set(eight));self.assertLessEqual(max(counts.values())-min(counts.values()),1)
            value=read_ref(ref);self.assertEqual(set(value['cases']),{'a','b'});self.assertEqual(value['evaluation_campaign'],evaluation)
            self.assertEqual(value['resources']['gpu7'],{'gpu':'7','slots':4})
            self.assertEqual({binding['resource'] for binding in value['cases'].values()},set(resources))
            for case in value['cases'].values():
                lock=read_ref(case['compile_runtime_ref']);self.assertEqual(lock['mode'],'calibration');self.assertEqual(lock['code_manifest'],code);self.assertNotIn('verification_policy_ref',case)

    def test_source_fixed_fixture_relations_use_mount_semantics_without_changing_objects(self):
        from task_generator.runtime_preparation import project_source_initial_relations
        config={'definition':{'scene':{'relations':[{'kind':'on','subject':'stand','target':'workspace.table'},{'kind':'on','subject':'tool','target':'workspace.table'}]}},'asset_bindings':[{'entity':'stand','manifest_id':'fixture'},{'entity':'tool','manifest_id':'object'}]}
        catalog={'assets':{'fixture':{'native_kind':'fixture','native_binding':{'joints':['hinge']},'scalar_joints':[{'joint_ref':'hinge'}],'source_refs':['source:stand']},'object':{'native_kind':'object','source_refs':['source:tool']}}}
        result=project_source_initial_relations(config,catalog)
        self.assertEqual([r['kind'] for r in result['config']['definition']['scene']['relations']],['fixed_to','on'])
        self.assertEqual(config['definition']['scene']['relations'][0]['kind'],'on')
        self.assertEqual(result['changes'][0]['original_relation']['kind'],'on')
        self.assertEqual(result['changes'][0]['source_refs'],['source:stand'])
