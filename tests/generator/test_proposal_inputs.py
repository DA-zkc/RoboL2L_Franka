import json
from pathlib import Path
import unittest
from task_generator.proposal_inputs import bind_catalog_snapshot,prepare_resolution_request
ROOT=Path(__file__).resolve().parents[2]
class ProposalSourceInputsTests(unittest.TestCase):
    def test_source_joint_dependencies_and_paired_goal_are_available_without_private_evidence(self):
        from task_generator.proposal_inputs import source_parameter_annotations
        native={'assets':{'armature':{'scalar_joints':[{'joint_ref':'{entity}_knob','limits':[-1,0]}],
            'evidence_source_joint_constraints':{'joints':[{'joint_ref':'{entity}_knob','qpos0':0}], 'equalities':[{'joint1':'{entity}_knob','joint2':'{entity}_passive','polycoef':[0,100,0,0,0]}],'source_xml':{'path':'private/source.xml'},'private_trace':'hidden'}}},
            'profiles':{'goal':{'benchmark_goal':{'joint_refs':['device_knob','device_passive'],'target':[-.9,-.009],'threshold_l2':.3,'comparison':'strict_l2_less_than','source_artifact':{'path':'source.py'}},'source_joint_couplings':[{'joint1':'device_knob','joint2':'device_passive','polycoef':[0,100,0,0,0],'source_artifact':{'path':'source.xml'}}]}}}
        annotation={'revision':'v1','profiles':{'physical':{'native_kind':'asset','native_ref':'armature','profile':{}},'goal':{'native_kind':'profile','native_ref':'goal','profile':{}}}}
        result=source_parameter_annotations(native,annotation)
        physical=result['profiles']['physical']['profile']['parameters']
        self.assertEqual(physical['source_joint_constraints']['equalities'][0]['polycoef'],[0,100,0,0,0])
        goal=result['profiles']['goal']['profile']['parameters']
        self.assertEqual(goal['benchmark_goal']['target'],[-.9,-.009])
        self.assertEqual(goal['source_joint_couplings'][0]['joint2'],'device_passive')
        self.assertNotIn('private_trace',json.dumps(result));self.assertNotIn('source_artifact',json.dumps(result));self.assertNotIn('private/source.xml',json.dumps(result))

    def setUp(self):
        self.native=json.loads((ROOT/'catalogs/unified/native-catalog-v1.json').read_text())
        self.annotations=json.loads((ROOT/'catalogs/unified/annotations-v1.json').read_text())
    def test_buildable_sources_still_require_actual_accepted_model_review(self):
        import tempfile
        task=json.loads((ROOT/'catalogs/unified/reference-configs/F04.json').read_text())['definition']
        with tempfile.TemporaryDirectory() as tmp:
            model=Path(tmp)/'model.json';model.write_text('{"model":"offline-no-api"}')
            with self.assertRaises((ValueError,FileNotFoundError)):
                prepare_resolution_request(task,self.native,self.annotations,pipeline_root=Path(tmp)/'pipeline',model_config=model,review_request_id='not-an-accepted-review')
            self.assertFalse(list((Path(tmp)/'pipeline').glob('*.request.json')))
    def test_fixed_plane_source_does_not_publish_sentinel_as_finite_asset_envelope(self):
        from task_generator.proposal_inputs import source_parameter_annotations
        native={'assets':{'a':{'measured_source_envelope':dict(collision_lower_m=[-1e10]*3,collision_upper_m=[1e10]*3,collision_radius_m=1e10),'evidence_source_joint_constraints':dict(joints=[],equalities=[],collision_inventory=dict(extent_kind='fixed_planes_with_finite_components',fixed_planes=[{'geom_id':0}],finite_component_bounds={'lower_m':[-1,-1,0],'upper_m':[1,1,2]},whole_asset_bounds=None))}},'profiles':{}}
        annotations={'revision':'v','profiles':{'p':{'native_kind':'asset','native_ref':'a','profile':{}}}}
        params=source_parameter_annotations(native,annotations)['profiles']['p']['profile']['parameters']
        self.assertNotIn('collision_radius_m',params)
        self.assertEqual(params['finite_component_bounds']['upper_m'],[1,1,2])
    def test_example_snapshot_cannot_become_live_evidence(self):
        with self.assertRaisesRegex(ValueError,'actual outer evidence'):
            bind_catalog_snapshot({'example_only':True},self.native,self.annotations)
    def test_geometry_parameters_are_public_allowlist_not_native_trace(self):
        from task_generator.proposal_inputs import source_parameter_annotations
        from task_generator.catalog_projection import project_catalog
        annotations=source_parameter_annotations(self.native,self.annotations)
        projection=project_catalog(self.native,annotations)
        self.assertEqual(projection['diagnostics'],[])
        physical=[p for p in projection['catalog']['profiles'] if p['kind']=='physical']
        self.assertTrue(all('collision_radius_m' in p['parameters'] for p in physical))
        self.assertNotIn('calibration_refs',json.dumps([p.get('parameters',{}) for p in projection['catalog']['profiles']]))
