import unittest

class SourceDomainTests(unittest.TestCase):
    def plane_fixture(self):
        task=dict(entities=[dict(id='fixture',asset_ref='base')],scene=dict(relations=[dict(kind='fixed_to',subject='fixture',target='workspace.world')]))
        inventory=dict(schema_version='native_collision_inventory_v1',extent_kind='fixed_planes_with_finite_components',physical_geom_ids=[0,1],fixed_planes=[dict(geom_id=0,fixed_to_world=True,body_chain=[dict(joint_count=0,weld_id=0,mocap_id=-1)])],unresolved_planes=[],unsupported_geom_ids=[],finite_component_bounds=dict(frame='world',lower_m=[-1,-1,0],upper_m=[1,1,2],geom_ids=[1],scope='finite_components_only_not_whole_asset_envelope'))
        assets={'base':dict(native_kind='fixture',measured_source_envelope={'collision_radius_m':1e10},evidence_source_joint_constraints=dict(collision_inventory=inventory))}
        cert=dict(workspace_anchor='workspace.world',recommended_bounds_m=dict(lower=[-1,-1,0],upper=[1,1,2]),max_translation_m=.05,max_rotation_deg=15)
        return task,assets,cert

    def test_fixed_plane_layout_recommendations_use_only_explicit_finite_components(self):
        from task_generator.source_domains import layout_domains
        from task_generator.catalog_projection import _validate
        task,assets,cert=self.plane_fixture();rows=layout_domains(task,assets,cert,'source:world')
        position=next(r for r in rows if r['field']=='position_m');_validate('ParameterDomain',position)
        self.assertEqual(position['lower'],[None]*3);self.assertLess(max(map(abs,position['recommended_upper'])),10)
        self.assertIn('finite_components_only_not_whole_asset_envelope',position['open_bound_basis'])
        self.assertIn('not reachability',position['open_bound_basis'])

    def test_unresolved_or_false_fixed_plane_proof_cannot_supply_finite_recommendations(self):
        from task_generator.source_domains import layout_domains
        for fault in ('moving','mocap','weld','missing_finite','inventory_partition'):
            task,assets,cert=self.plane_fixture();i=assets['base']['evidence_source_joint_constraints']['collision_inventory']
            if fault=='moving':i['fixed_planes'][0]['body_chain'][0]['joint_count']=1
            if fault=='mocap':i['fixed_planes'][0]['body_chain'][0]['mocap_id']=2
            if fault=='weld':i['fixed_planes'][0]['body_chain'][0]['weld_id']=1
            if fault=='missing_finite':i['finite_component_bounds']=None
            if fault=='inventory_partition':i['physical_geom_ids'].append(2)
            with self.subTest(fault=fault),self.assertRaises(ValueError):layout_domains(task,assets,cert,'source:world')

    def test_world_certificate_attachment_uses_the_generic_workspace_recipe(self):
        from task_generator.source_domains import attach_source_domains
        result=attach_source_domains(dict(assets={},profiles={},structures={}),dict(assets={},profiles={},structures={},source_refs=[],revision='test'),dict(records={}),dict(workspace_anchor='workspace.world',source_refs=['source:world']))
        recipes=[p['domain_recipe']['kind'] for p in result['annotations']['profiles'].values() if 'domain_recipe' in p]
        self.assertEqual(recipes,['source_supported_workspace_v1'])

    def test_world_fixture_and_supported_child_use_open_source_workspace_domains(self):
        from task_generator.source_domains import layout_domains
        from task_generator.catalog_projection import _validate
        from task_proposer.domains import contains
        task=dict(entities=[dict(id='fixture',asset_ref='base'),dict(id='object',asset_ref='item')],scene=dict(relations=[dict(kind='fixed_to',subject='fixture',target='workspace.world'),dict(kind='on',subject='object',target='fixture')]))
        assets={'base':dict(native_kind='fixture',measured_source_envelope={'collision_radius_m':2.}), 'item':dict(measured_source_envelope={'collision_radius_m':.05})}
        cert=dict(schema_version='source_workspace_domain_certificate_v1',workspace_anchor='workspace.world',recommended_bounds_m=dict(lower=[-2,-2,0],upper=[2,2,3]),max_translation_m=.05,max_rotation_deg=15)
        rows=layout_domains(task,assets,cert,'source:world')
        for row in rows:_validate('ParameterDomain',row)
        positions=[r for r in rows if r['field']=='position_m']
        self.assertEqual(len(positions),2)
        for row in positions:
            self.assertEqual(row['lower'],[None]*3)
            self.assertTrue(contains(row,[4,2,1.8]))
            self.assertFalse(contains(row,[float('inf'),0,0]))
        task['scene']['relations'][0]['target']='workspace.table'
        with self.assertRaises(ValueError):layout_domains(task,assets,cert,'source:world')

    def test_world_anchor_does_not_fabricate_support_for_free_objects(self):
        from task_generator.source_domains import layout_domains
        task=dict(entities=[dict(id='item',asset_ref='item')],scene=dict(relations=[dict(kind='fixed_to',subject='item',target='workspace.world')]))
        cert=dict(workspace_anchor='workspace.world',recommended_bounds_m=dict(lower=[-1,-1,0],upper=[1,1,2]),max_translation_m=.05,max_rotation_deg=15)
        with self.assertRaises(ValueError):layout_domains(task,{'item':dict(native_kind='object',measured_source_envelope={'collision_radius_m':.1})},cert,'source:world')

    def test_generic_workspace_recipe_projects_without_a_family_branch(self):
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_generator_inputs,record_sha256
        native,annotations,task=synthetic_ready_control()
        workspace=task['scene']['workspace_profile']
        annotations['profiles'][workspace]['domain_recipe']=dict(kind='source_supported_workspace_v1',certificate=dict(table_full_size_m=[1,1,.05],table_offset_m=[0,0,.9],max_translation_m=.05,max_rotation_deg=15))
        for mid,asset in native['assets'].items():
            asset['measured_source_envelope']={'collision_radius_m':.1}
            annotations['assets'][mid]['native_sha256']=record_sha256(asset)
        for row in annotations['profiles'].values():
            if row['native_kind']=='asset':row['native_sha256']=record_sha256(native['assets'][row['native_ref']])
        result=project_generator_inputs(task,native,annotations)
        self.assertEqual(result['status'],'projected',result['diagnostics'])
        from task_generator.catalog_projection import project_catalog
        catalog=project_catalog(native,annotations)['catalog']
        for wrapper in result['generator_inputs']['profiles']:
            self.assertIn(wrapper['profile'],catalog['profiles'])

    def test_domains_follow_geometry_and_scene_count_not_reference_pose(self):
        from task_generator.source_domains import layout_domains
        task=dict(entities=[dict(id='a',asset_ref='asset:a'),dict(id='b',asset_ref='asset:b')],scene=dict(relations=[dict(kind='on',subject='a',target='workspace.table'),dict(kind='on',subject='b',target='a')]))
        assets={'asset:a':dict(measured_source_envelope={'collision_radius_m':.1}),'asset:b':dict(measured_source_envelope={'collision_radius_m':.2})}
        certificate=dict(table_full_size_m=[1,1.2,.05],table_offset_m=[0,0,.9],max_translation_m=.05,max_rotation_deg=15)
        rows=layout_domains(task,assets,certificate,'workspace:measured')
        a=next(r for r in rows if r['entity']=='a' and r['field']=='position_m')
        self.assertAlmostEqual(a['lower'][0],-.6)
        self.assertAlmostEqual(a['upper'][2],1.5)
        radius=next(r for r in rows if r['field']=='position_radius_m')
        self.assertEqual(radius['upper'],[.025])
        task['entities'].append(dict(id='c',asset_ref='asset:a'));task['scene']['relations'].append(dict(kind='inside',subject='c',target='b'))
        larger=layout_domains(task,assets,certificate,'workspace:measured')
        self.assertGreater(next(r for r in larger if r['entity']=='a' and r['field']=='position_m')['upper'][2],a['upper'][2])
    def test_no_source_envelope_is_a_real_missing_domain(self):
        from task_generator.source_domains import layout_domains
        with self.assertRaises(ValueError):layout_domains(dict(entities=[dict(id='a',asset_ref='a')],scene=dict(relations=[])),{'a':{}},{},'p')
    def test_supported_overhang_uses_ancestor_extent_and_fixed_roots_are_open(self):
        from task_generator.source_domains import layout_domains
        from task_proposer.domains import contains,intersects
        task=dict(entities=[dict(id='base',asset_ref='base'),dict(id='child',asset_ref='child')],scene=dict(relations=[dict(kind='on',subject='base',target='workspace.table'),dict(kind='on',subject='child',target='base')]))
        assets={'base':dict(measured_source_envelope={'collision_radius_m':.3}),'child':dict(measured_source_envelope={'collision_radius_m':.05})}
        cert=dict(table_full_size_m=[1,1,.05],table_offset_m=[0,0,.9],max_translation_m=.05,max_rotation_deg=15)
        rows=layout_domains(task,assets,cert,'source');child=next(r for r in rows if r['entity']=='child' and r['field']=='position_m')
        self.assertGreaterEqual(child['upper'][0],1.1)
        assets['base']['native_kind']='fixture';rows=layout_domains(task,assets,cert,'source');child=next(r for r in rows if r['entity']=='child' and r['field']=='position_m')
        self.assertEqual(child['lower'],[None]*3);self.assertTrue(contains(child,[2,1,3]));self.assertFalse(contains(child,[float('inf'),0,0]))
        bounded=dict(child,lower=[0,0,0],upper=[1,1,1]);self.assertTrue(intersects([child,bounded]));self.assertFalse(contains(bounded,[2,1,3]))
        bad=dict(child,field='joints',lower=[None],upper=[None])
        with self.assertRaises(ValueError):contains(bad,[0])
    def test_contract_allows_only_explicit_open_position_endpoints(self):
        from task_generator.catalog_projection import _validate
        valid=dict(entity='fixture',field='position_m',lower=[None,None,None],upper=[None,None,None],unit='m',source_ref='source:fixed-root',open_bound_basis='Actual source fixed world root has no scalar mount-position restriction.',recommended_lower=[-.5,-.6,.8],recommended_upper=[.5,.6,1.2])
        _validate('ParameterDomain',valid)
        with self.assertRaises(ValueError):_validate('ParameterDomain',dict(valid,field='rpy_rad',unit='rad'))
        broken=dict(valid);broken.pop('open_bound_basis')
        with self.assertRaises(ValueError):_validate('ParameterDomain',broken)

    def test_public_proposal_and_generator_share_support_path_contract(self):
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_catalog,project_generator_inputs,record_sha256
        from task_proposer.source_support import proposal_support_issue
        native,annotations,task=synthetic_ready_control()
        annotations['profiles'][task['scene']['workspace_profile']]['domain_recipe']=dict(kind='source_supported_tabletop_v1',certificate=dict(table_full_size_m=[1,1,.05],table_offset_m=[0,0,.9],max_translation_m=.05,max_rotation_deg=15))
        for mid,asset in native['assets'].items():
            asset['measured_source_envelope']={'collision_radius_m':.1}
            annotations['assets'][mid]['native_sha256']=record_sha256(asset)
        for row in annotations['profiles'].values():
            if row['native_kind']=='asset':row['native_sha256']=record_sha256(native['assets'][row['native_ref']])
        catalog=project_catalog(native,annotations)['catalog']
        self.assertIsNone(proposal_support_issue(task,catalog))
        task['scene']['relations']=[]
        issue=proposal_support_issue(task,catalog)
        self.assertEqual(issue['code'],'source_support_path_missing')
        result=project_generator_inputs(task,native,annotations)
        self.assertEqual(result['status'],'skip')
        self.assertEqual(result['diagnostics'][0]['reason'],issue['detail'])
