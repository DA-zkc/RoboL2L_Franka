import copy
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).parents[2]


class PlacementCatalogTests(unittest.TestCase):
    def inputs(self,family):
        folder=ROOT/'tests/fixtures/placement_bridge'
        return [json.loads(p.read_text()) for p in [folder/(family+'-catalog.json'),folder/(family+'-config.json'),ROOT/'catalogs/semantic/placement'/(family+'-v1.json')]]

    def test_actual_source_pairs_project_complete_candidate_semantics(self):
        import task_generator
        self.assertTrue((Path(task_generator.__file__).parent/'placement_catalog.py').is_file(),'source-family bridge is absent')
        from task_generator.placement_catalog import prepare_candidate
        for family in ('F02','F03'):
            n,c,a=self.inputs(family);before=copy.deepcopy((n,c,a));r=prepare_candidate(n,c,a)
            self.assertEqual((n,c,a),before);self.assertEqual(r['native_catalog'],n)
            self.assertEqual(r['config']['definition']['goal'],c['definition']['goal'])
            self.assertEqual(r['generator_projection']['status'],'skip')
            self.assertEqual(r['catalog_projection']['capability_status'][family],'candidate_only')
            self.assertEqual(len(r['catalog_projection']['catalog']['assets']),2)
            self.assertFalse(r['catalog_projection']['diagnostics'])
            self.assertNotIn('Lift',r['config']['definition']['learning_intent']['question'])
            self.assertFalse(r['qualified'])

    def test_changed_goal_source_asset_or_spurious_enabled_flag_is_rejected(self):
        import task_generator
        self.assertTrue((Path(task_generator.__file__).parent/'placement_catalog.py').is_file(),'source-family bridge is absent')
        from task_generator.placement_catalog import prepare_candidate
        for mutation in ('goal','source_asset','enabled'):
            n,c,a=self.inputs('F03')
            if mutation=='goal':c['definition']['goal']['conditions'][0]['target']='container'
            if mutation=='source_asset':next(iter(n['assets'].values()))['native_binding']['geoms'].append('{entity}_fake')
            if mutation=='enabled':next(iter(n['profiles'].values()))['enabled']=True
            with self.assertRaises(ValueError):prepare_candidate(n,c,a)

    def test_explicit_profile_namespaces_preserve_physical_task_and_original_records(self):
        import task_generator.placement_catalog as bridge
        self.assertTrue(hasattr(bridge,'namespace_candidate'),'explicit profile namespace bridge missing')
        from task_generator.compiler import physical_identity
        from task_generator.config import resolve_bindings
        names=json.loads((ROOT/'catalogs/semantic/placement/profile-namespaces-v2.json').read_text())['families']
        for family in ('F02','F03'):
            n,c,a=self.inputs(family);before=copy.deepcopy((n,c,a));result=bridge.namespace_candidate(n,c,a,names[family]);new=result['native_catalog'];config=result['config']
            self.assertEqual((n,c,a),before);self.assertEqual(new['assets'],n['assets']);self.assertEqual(new['structures'],n['structures'])
            self.assertEqual(config['definition']['goal'],c['definition']['goal'])
            for old,renamed in names[family]['profile_ids'].items():self.assertEqual(new['profiles'][renamed],n['profiles'][old]);self.assertNotIn(old,new['profiles'])
            self.assertEqual(physical_identity(c,resolve_bindings(c,n,mode='calibration'),n),physical_identity(config,resolve_bindings(config,new,mode='calibration'),new))
            self.assertEqual(result['generator_projection']['status'],'skip');self.assertFalse(result['catalog_projection']['diagnostics'])

    def test_three_family_catalog_merge_preserves_base_and_rejects_profile_overwrite(self):
        import task_generator.placement_catalog as bridge
        self.assertTrue(hasattr(bridge,'merge_catalogs'),'strict catalog merge missing')
        from task_generator.catalog_projection import project_catalog
        n=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-native-catalog.json').read_text());a=json.loads((ROOT/'catalogs/semantic/native-tabletop-v1.json').read_text());a['structures']={k:v for k,v in a['structures'].items() if k in n['structures']};before=copy.deepcopy((n,a))
        raw=[self.inputs(f) for f in ('F02','F03')]
        with self.assertRaises(ValueError):bridge.merge_catalogs(n,a,[(x[0],x[2]) for x in raw])
        names=json.loads((ROOT/'catalogs/semantic/placement/profile-namespaces-v2.json').read_text())['families']
        candidates=[bridge.namespace_candidate(*values,names[f]) for f,values in zip(('F02','F03'),raw)]
        merged=bridge.merge_catalogs(n,a,[(x['native_catalog'],x['annotations']) for x in candidates])
        self.assertEqual((n,a),before)
        for kind in ('profiles','assets','structures'):
            for key,row in n[kind].items():self.assertEqual(merged['native_catalog'][kind][key],row)
        projected=project_catalog(merged['native_catalog'],merged['annotations'])
        self.assertEqual(len(projected['catalog']['structures']),3);self.assertEqual(len(projected['catalog']['assets']),5)
        self.assertFalse(projected['diagnostics']);self.assertEqual(projected['capability_status']['F02'],'candidate_only');self.assertEqual(projected['capability_status']['F03'],'candidate_only')

    def test_namespace_cannot_rename_unbound_source_or_overwrite_other_profile(self):
        import task_generator.placement_catalog as bridge
        self.assertTrue(hasattr(bridge,'namespace_candidate'),'explicit profile namespace bridge missing')
        names=json.loads((ROOT/'catalogs/semantic/placement/profile-namespaces-v2.json').read_text())['families']['F02']
        for bad in ('source','collision'):
            n,c,a=self.inputs('F02');row=copy.deepcopy(names)
            if bad=='source':row['native_catalog_sha256']='0'*64
            else:row['profile_ids']['runtime:fixed_panda_v1']=c['verification_profile']
            with self.assertRaises(ValueError):bridge.namespace_candidate(n,c,a,row)

    def test_composition_rejects_old_compile_proof_and_different_sdk(self):
        import task_generator.placement_catalog as bridge
        n,c,a=self.inputs('F02')
        for bad in ('old_proof','sdk'):
            base=copy.deepcopy(n);candidate=copy.deepcopy(n)
            if bad=='old_proof':base['runtime_lock']['proof_native_compile_runtime']={'path':'old_catalog_lock','sha256':'0'*64}
            else:candidate['runtime_lock']['mujoco']='different'
            with self.assertRaises(ValueError):bridge.merge_catalogs(base,a,[(candidate,a)])


if __name__=='__main__':unittest.main()
