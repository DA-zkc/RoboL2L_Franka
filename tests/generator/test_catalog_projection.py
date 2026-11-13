"""Offline projection guards; actual candidate data never upgraded as evidence.

Ready controls below are explicitly synthetic UNIT INPUTS, not enabled catalogs.
"""
import copy
import json
from pathlib import Path
import unittest
from task_generator.catalog_projection import project_catalog, project_generator_inputs, record_sha256

ROOT=Path(__file__).resolve().parents[2]


def actual():
    native=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-native-catalog.json').read_text())
    annotations=json.loads((ROOT/'catalogs/semantic/native-tabletop-v1.json').read_text())
    task=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-config.json').read_text())['definition']
    return native,annotations,task


def synthetic_ready_control(multiple=False,scalar=False):
    # Calibration flags and domains here test branches only, never exported.
    n,a,t=actual();a['structures']={key:value for key,value in a['structures'].items() if key in n['structures']}
    for row in list(n['assets'].values())+list(n['profiles'].values())+list(n['structures'].values()):row.update(status='enabled',enabled=True,calibration_status='calibrated',calibration_refs=['unit-test-only-not-native-evidence'])
    sid=next(iter(n['structures']));mid=next(iter(n['assets']));init=t['initialization']['profile_ref'];physical=a['assets'][mid]['semantics']['physical_definition_ref']
    domains=[]
    for field,lo,hi,unit in [('position_m',[-.2,-.2,.8],[.2,.2,1.2],'m'),('rpy_rad',[0,0,-.2],[0,0,.2],'rad'),('position_radius_m',[0],[.02],'m'),('rotation_radius_rad',[0],[.05],'rad')]:domains.append(dict(role='object',field=field,lower=lo,upper=hi,unit=unit,source_ref=init))
    a['profiles'][init]['parameter_domains']=domains
    if multiple:
        n['structures'][sid]['max_conditions']=2;a['structures'][sid]['structure']['roles'][0]['max_count']=2
        t['entities'].append(dict(t['entities'][0],id='second'));t['references'][0]['role_bindings'][0]['entities'].append('second')
        t['goal']['conditions'].append(dict(t['goal']['conditions'][0],id='second_lifted',subject='second'))
    if scalar:
        joint=dict(joint_ref='{entity}_source_slide',joint_type='slide',limits=[-.16,.01],axis=[0,1,0],mechanism='prismatic_drawer')
        n['assets'][mid]['scalar_joints']=[joint];n['assets'][mid]['native_binding']['joints']=[joint['joint_ref']]
        a['assets'][mid]['semantics']['parts'].append(dict(name=joint['joint_ref'],kind='joint',affordances=[],profile_ref=physical,native_kind='joint',native_ref=joint['joint_ref'],unit='m'))
    for mid,row in a['assets'].items():row['native_sha256']=record_sha256(n['assets'][mid])
    for ref,row in a['profiles'].items():row['native_sha256']=record_sha256(n['assets' if row['native_kind']=='asset' else 'profiles'][row['native_ref']])
    a['structures'][sid]['native_sha256']=record_sha256(n['structures'][sid])
    return n,a,t


class CatalogProjectionTests(unittest.TestCase):
    def test_real_candidate_lift_projects_complete_semantics_without_becoming_ready(self):
        n,a,t=actual();before=copy.deepcopy((n,a));p=project_catalog(n,a)
        self.assertEqual((n,a),before);self.assertEqual(p['capability_status']['F01'],'candidate_only')
        self.assertEqual(p['catalog']['assets'][0]['status'],'buildable')
        structure=p['catalog']['structures'][0]
        self.assertEqual(structure['goal_template']['conditions'][0]['predicate'],'lifted_held')
        self.assertEqual(structure['operation_graph']['nodes'][0]['completion_condition_ids'],['lifted'])
        self.assertEqual(structure['roles'][0]['max_count'],1)
        result=project_generator_inputs(t,n,a);self.assertEqual(result['status'],'skip');self.assertIsNone(result['generator_inputs'])
        codes={d['code'] for d in result['diagnostics']};self.assertNotIn('calibration_unavailable',codes);self.assertIn('hard_domain_missing',codes)
        self.assertNotIn('procedural_xml',json.dumps(p['catalog']));self.assertNotIn('runtime_lock',json.dumps(p['catalog']))

    def test_missing_annotation_and_source_digest_drift_cannot_be_inferred(self):
        for change in ('missing','digest','physical'):
            n,a,t=actual();mid=next(iter(n['assets']))
            if change=='missing':a['assets'].clear()
            if change=='digest':n['assets'][mid]['native_binding']['sites'].append('{entity}_invented_site')
            if change=='physical':del a['profiles'][a['assets'][mid]['semantics']['physical_definition_ref']]
            p=project_catalog(n,a);self.assertFalse(p['catalog']['assets']);self.assertEqual(project_generator_inputs(t,n,a)['status'],'skip')

    def test_source_bdlldefinitions_are_explicit_and_not_enabled_without_assets_profiles(self):
        n,a,t=actual();native=json.loads((ROOT/'catalogs/structures/native-tabletop-v2.json').read_text())['structures'];n['structures'].update(native)
        p=project_catalog(n,a)
        self.assertEqual(p['capability_status']['F02'],'candidate_only');self.assertEqual(p['capability_status']['F03'],'candidate_only')
        self.assertTrue(any(d['code']=='structure_profile_missing' for d in p['diagnostics']))
        for row in a['structures'].values():
            self.assertTrue(row['structure']['roles']);self.assertTrue(row['structure']['fixed_requirements']);self.assertTrue(row['structure']['operation_graph']['nodes'][0]['completion_condition_ids'])

    def test_synthetic_multi_target_projection_preserves_source_multiplicity_and_entity_domains(self):
        from task_proposer.bindings import validate_resolution
        from task_proposer.contracts import validate_document
        n,a,t=synthetic_ready_control(multiple=True);r=project_generator_inputs(t,n,a)
        self.assertEqual(r['status'],'projected',r);inputs=r['generator_inputs'];validate_document('generator_inputs_v1',inputs)
        self.assertEqual(inputs['approved_task'],t);self.assertEqual(len(inputs['approved_task']['goal']['conditions']),2)
        init=next(p for p in inputs['profiles'] if p['profile']['kind']=='initialization')
        self.assertEqual({d['entity'] for d in init['parameter_domains']},{'object','second'})
        self.assertEqual(len(init['parameter_domains']),8)
        self.assertNotIn('unit-test-only-not-native-evidence',json.dumps(inputs))

    def test_every_scalar_joint_gets_concrete_part_name_and_actual_source_unit_limits(self):
        n,a,t=synthetic_ready_control(multiple=True,scalar=True);r=project_generator_inputs(t,n,a);self.assertEqual(r['status'],'projected',r)
        domains=[d for p in r['generator_inputs']['profiles'] for d in p['parameter_domains'] if d['field']=='joints']
        self.assertEqual({d['joint_ref'] for d in domains},{'object_source_slide','second_source_slide'})
        self.assertTrue(all(d['unit']=='m' and d['lower']==[-.16] and d['upper']==[.01] for d in domains))
        for mutation in ('unit','omit','invented'):
            broken=copy.deepcopy(a);part=broken['assets'][next(iter(n['assets']))]['semantics']['parts'][-1]
            if mutation=='unit':part['unit']='rad'
            if mutation=='omit':broken['assets'][next(iter(n['assets']))]['semantics']['parts'].pop()
            if mutation=='invented':part['native_ref']='{entity}_guessed'
            self.assertEqual(project_generator_inputs(t,n,broken)['status'],'skip')

    def test_missing_domains_bad_goals_and_unready_checker_are_not_silently_repaired(self):
        for change in ('domain','checker','goal','count','profile'):
            n,a,t=synthetic_ready_control()
            if change=='domain':a['profiles'][t['initialization']['profile_ref']]['parameter_domains'].pop()
            if change=='checker':
                ref=t['goal']['checker_profile'];n['profiles'][ref]['status']='disabled';a['profiles'][ref]['native_sha256']=record_sha256(n['profiles'][ref])
            if change=='goal':t['goal']['conditions'][0]['target']='workspace.invented'
            if change=='count':t['references'][0]['role_bindings'][0]['entities'].append('invented')
            if change=='profile':t['runtime_profile']='runtime:invented'
            self.assertEqual(project_generator_inputs(t,n,a)['status'],'skip',change)

    def test_private_source_fields_and_priors_never_enter_model_catalog(self):
        n,a,t=actual();n['raw_oracle']={'solution':'private'};n['meta_library']={'private':'state'}
        p=project_catalog(n,a);encoded=json.dumps(p['catalog'])
        for word in ('raw_oracle','meta_library','source_hashes','procedural_xml','source_seed'):self.assertNotIn(word,encoded)

    def test_conflicting_cumulative_domains_and_invented_joint_domain_are_rejected(self):
        for change in ('intersection','joint','unit'):
            n,a,t=synthetic_ready_control(scalar=True);ref=t['initialization']['profile_ref'];domains=a['profiles'][ref]['parameter_domains']
            if change=='intersection':domains.append(dict(domains[0],lower=[1.,1.,1.],upper=[2.,2.,2.]))
            if change=='joint':domains.append(dict(role='object',field='joints',joint_ref='{entity}_invented',lower=[0.],upper=[0.],unit='m',source_ref=ref))
            if change=='unit':domains.append(dict(role='object',field='joints',joint_ref='{entity}_source_slide',lower=[0.],upper=[0.],unit='rad',source_ref=ref))
            self.assertEqual(project_catalog(n,a)['capability_status']['F01'],'candidate_only',change)
            self.assertEqual(project_generator_inputs(t,n,a)['status'],'skip',change)

    def test_native_binding_templates_cannot_use_attribute_or_format_expressions(self):
        n,a,t=synthetic_ready_control();mid=next(iter(n['assets']));bad='{entity.__class__}_body'
        n['assets'][mid]['native_binding']['body']=bad;a['assets'][mid]['semantics']['parts'][0]['native_ref']=bad
        a['assets'][mid]['native_sha256']=record_sha256(n['assets'][mid]);physical=a['assets'][mid]['semantics']['physical_definition_ref'];a['profiles'][physical]['native_sha256']=record_sha256(n['assets'][mid])
        self.assertEqual(project_generator_inputs(t,n,a)['status'],'skip')

    def test_projected_concrete_multi_instance_joint_domains_roundtrip_resolution_guard(self):
        from task_proposer.bindings import validate_resolution
        from task_proposer.contracts import validate_document
        n,a,t=synthetic_ready_control(multiple=True,scalar=True);r=project_generator_inputs(t,n,a);self.assertEqual(r['status'],'projected',r)
        inputs=r['generator_inputs'];config=json.loads((ROOT/'tests/fixtures/catalog_projection/source-cube-config.json').read_text());config['definition']=t
        asset=inputs['asset_catalog'][0];config['asset_bindings']=[];config['initialization_parameters']=[];config['parameter_sources']=[]
        for index,entity in enumerate(t['entities']):
            name=entity['id'];config['asset_bindings'].append(dict(entity=name,asset_ref=asset['asset_ref'],manifest_id=asset['manifest_id']))
            config['initialization_parameters'].append(dict(entity=name,position_m=[0.,0.,1.],rpy_rad=[0.,0.,0.],position_distribution='uniform_disk_xy',position_radius_m=0.,rotation_distribution='uniform_yaw',rotation_radius_rad=0.,joints=[dict(joint_ref=name+'_source_slide',distribution='constant',range_rad_or_m=[0.,0.])]))
            for p in inputs['profiles']:
                if any(d['entity']==name for d in p['parameter_domains']):config['parameter_sources'].append(dict(json_pointer='/initialization_parameters/'+str(index),source_ref=p['profile']['id'],kind='hard_profile',explanation='Synthetic unit-only legal domain citation.'))
        value=dict(schema_version='generator_result_v1',example_only=False,task_id=t['task_id'],status='resolved',config=config,diagnostics=[])
        validate_document('generator_result_v1',value);validate_resolution(value,inputs)
        config['initialization_parameters'][1]['joints'][0]['range_rad_or_m']=[.1,.1]
        with self.assertRaisesRegex(ValueError,'range'):validate_resolution(value,inputs)

    def test_fixed_source_joints_and_semantic_part_types_cannot_be_hidden(self):
        for change in ('untyped_fixture','part_type'):
            n,a,t=synthetic_ready_control();mid=next(iter(n['assets']));semantics=a['assets'][mid]['semantics']
            if change=='untyped_fixture':
                n['assets'][mid]['native_kind']='fixture'
                a['assets'][mid]['native_sha256']=record_sha256(n['assets'][mid]);a['profiles'][semantics['physical_definition_ref']]['native_sha256']=record_sha256(n['assets'][mid])
            else:semantics['parts'][0]['kind']='site'
            self.assertEqual(project_generator_inputs(t,n,a)['status'],'skip',change)

    def test_directory_order_does_not_depend_on_json_object_insertion_order(self):
        n,a,t=actual();reordered=copy.deepcopy(a)
        for key in ('assets','profiles','structures'):reordered[key]=dict(reversed(list(a[key].items())))
        self.assertEqual(project_catalog(n,a)['catalog'],project_catalog(n,reordered)['catalog'])

    def test_source_achievement_set_cannot_sneak_in_an_order_edge(self):
        n,a,t=synthetic_ready_control(multiple=True);sid=next(iter(n['structures']));s=a['structures'][sid]['structure'];s['roles'][0]['max_count']=1
        goal=s['goal_template'];goal['mode']='achievement_set';s['goal_modes']=['achievement_set'];goal['conditions'].append(dict(goal['conditions'][0],id='again'));goal['order_edges']=[['lifted','again']]
        s['operation_graph']['nodes'][0]['completion_condition_ids'].append('again')
        self.assertFalse(project_catalog(n,a)['catalog']['structures'])


if __name__=='__main__':unittest.main()
