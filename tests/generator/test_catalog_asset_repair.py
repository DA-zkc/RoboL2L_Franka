import copy
import unittest


class CatalogAssetRepairTests(unittest.TestCase):
    def test_source_joint_capability_binds_actual_metadata_without_changing_asset(self):
        from task_generator.catalog_asset_repair import bind_source_joint_goal,source_rotary_profile
        from task_generator.catalog_projection import record_sha256
        main=dict(joint_ref='{entity}_turn',joint_type='hinge',axis=[0,0,1],limits=[-2.,0.]);passive=dict(joint_ref='{entity}_slide',joint_type='slide',axis=[0,0,1],limits=[-.02,0.])
        asset=dict(asset_ref='asset:source',scalar_joints=[main,passive],source_refs=['source:geometry'],evidence_source_joint_constraints=dict(schema_version='source_joint_constraints_v1',joints=[main,passive],equalities=[dict(joint1='{entity}_turn',joint2='{entity}_slide',polycoef=[0,100,0,0,0],active=True)]))
        n=dict(assets={'manifest:source':asset},profiles={});a=dict(assets={'manifest:source':dict(native_sha256=record_sha256(asset),semantics=dict(affordances=['existing']))},profiles={},revision='source')
        p=source_rotary_profile('x',source_ref=dict(path='/goal.py',sha256='a'*64),geometry_ref=dict(path='/model.xml',sha256='b'*64),knob_joint='turn',passive_joint='slide',target=[-1.,-.01],threshold_l2=.3,coefficient=100,source_joint=main,require_released=False)
        before=copy.deepcopy((n,a));r=bind_source_joint_goal(n,a,'manifest:source',p,entity='x',affordance='source:rotary_knob')
        self.assertEqual((n,a),before);self.assertEqual(r['catalog']['assets'],n['assets'])
        self.assertEqual(set(r['annotations']['assets']['manifest:source']['semantics']['affordances']),{'existing','source:rotary_knob'})
        self.assertEqual(r['catalog']['profiles'][r['profile_ref']]['benchmark_goal'],p['benchmark_goal'])
        bad=copy.deepcopy(p);bad['source_joint_couplings'][0]['polycoef'][1]=99
        with self.assertRaisesRegex(ValueError,'actual source equality'):bind_source_joint_goal(n,a,'manifest:source',bad,entity='x',affordance='source:rotary_knob')

    def test_background_rebind_keeps_all_entities_goals_and_joint_initializations(self):
        from task_generator.catalog_asset_repair import replace_asset
        c=dict(definition={'entities':[{'id':'background','asset_ref':'old'},{'id':'subject','asset_ref':'subject'}],'goal':{'conditions':[{'id':'g','subject':'subject'}]}},asset_bindings=[{'entity':'background','manifest_id':'old-mid','asset_ref':'old'},{'entity':'subject','manifest_id':'subject-mid','asset_ref':'subject'}],initialization_parameters=[{'entity':'background','joints':[{'joint_ref':'oldjoint'}]},{'entity':'subject','joints':[]}])
        before=copy.deepcopy(c)
        row=replace_asset(c,'background','new-mid',{'asset_ref':'new','scalar_joints':[]})
        self.assertEqual(row['definition']['goal'],before['definition']['goal'])
        self.assertEqual([e['id'] for e in row['definition']['entities']],['background','subject'])
        self.assertEqual(row['initialization_parameters'][0]['joints'],[])
        self.assertEqual(c,before)

    def test_rotary_profile_keeps_benchmark_two_coordinate_goal_and_full_source_limits(self):
        from task_generator.catalog_asset_repair import source_rotary_profile
        p=source_rotary_profile('device',source_ref={'path':'/locked/goal.py','sha256':'a'*64},geometry_ref={'path':'/locked/model.xml','sha256':'b'*64},knob_joint='knob_Joint_4',passive_joint='burner_Joint_4',target=[-.92,-.01],threshold_l2=.3,coefficient=174.,source_joint={'joint_type':'hinge','axis':[0,1,0],'limits':[-2.,.1]},require_released=False)
        self.assertEqual(p['benchmark_goal']['joint_refs'],['device_knob_Joint_4','device_burner_Joint_4'])
        self.assertEqual(p['benchmark_goal']['target'],[-.92,-.01]);self.assertEqual(p['benchmark_goal']['threshold_l2'],.3)
        self.assertEqual(p['limits'],[-2.,.1]);self.assertEqual(p['axis'],[0,1,0]);self.assertEqual(p['source_joint_couplings'][0]['polycoef'],[0,174.,0,0,0])
