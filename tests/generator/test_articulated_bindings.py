import copy
import random
import unittest
from runtime_plugins.tg_generated_env.articulated import validate_articulation, evaluate_joint_state
from runtime_plugins.tg_generated_env.native_domain import sample_initialization


class ArticulationTests(unittest.TestCase):
    def profile(self,family):
        mechanism,kind={'F09':('prismatic_drawer','slide'),'F10':('hinged_door','hinge'),'F11a':('rotary_knob','hinge'),'F11b':('pivot_lever','hinge')}[family]
        return dict(mechanism=mechanism,joint_ref='device_joint',joint_type=kind,axis=[0,0,1],limits=[0,1],target_interval=[.7,.9],state_label='open',source_refs=['source@locked'],geometry_refs=['source:geometry@sha256'],require_released=False)
    def test_each_mechanism_has_native_positive_negative_intervals(self):
        for family in ('F09','F10','F11a','F11b'):
            p=self.profile(family);validate_articulation(family,p)
            self.assertTrue(evaluate_joint_state(.8,p,grasped=False,gripper_contact=False))
            for value in (0.,.6,.95,1.01):self.assertFalse(evaluate_joint_state(value,p,grasped=False,gripper_contact=False))
    def test_hinge_alone_cannot_be_claimed_as_knob_or_lever(self):
        for family in ('F11a','F11b'):
            p=self.profile('F10')
            with self.assertRaisesRegex(ValueError,'mechanism'):validate_articulation(family,p)
        p=self.profile('F11b');p['geometry_refs']=[]
        with self.assertRaisesRegex(ValueError,'geometry'):validate_articulation('F11b',p)
    def test_axis_limits_and_release_are_not_relaxed(self):
        p=self.profile('F09');p['axis']=[0,0,0]
        with self.assertRaisesRegex(ValueError,'axis'):validate_articulation('F09',p)
        p=self.profile('F10');p['target_interval']=[.9,1.1]
        with self.assertRaisesRegex(ValueError,'limits'):validate_articulation('F10',p)
        p=self.profile('F11a');p['require_released']=True
        self.assertFalse(evaluate_joint_state(.8,p,grasped=True,gripper_contact=True))
    def test_scalar_initialization_preserves_declared_full_interval(self):
        param=dict(entity='device',position_m=[0,0,.9],rpy_rad=[0,0,0],position_distribution='uniform_disk_xy',position_radius_m=0,rotation_distribution='uniform_yaw',rotation_radius_rad=0,joints=[dict(joint_ref='device_joint',distribution='uniform',range_rad_or_m=[-.16,0])])
        rows=[sample_initialization([param],random.Random(seed))[0]['joints'][0]['value'] for seed in range(500)]
        self.assertLess(min(rows),-.155);self.assertGreater(max(rows),-.005)
        self.assertEqual(param['joints'][0]['range_rad_or_m'],[-.16,0])

class ArticulatedCompilerTests(unittest.TestCase):
    def test_background_free_prop_and_fixed_support_are_not_goal_mechanisms(self):
        from task_generator.config import resolve_bindings
        for fixed in (False,True):
            config,catalog=self.fixture('F09');background=catalog['assets'][config['asset_bindings'][1]['manifest_id']]
            background.pop('scalar_joints');background['native_kind']='fixture' if fixed else 'object'
            background['native_binding']['joints']=[] if fixed else ['{entity}_joint0']
            config['initialization_parameters'][1]['joints']=[]
            self.assertEqual(len(resolve_bindings(config,catalog)['assets']),2)

    def test_background_other_mechanism_still_requires_source_and_complete_init(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F09');background=catalog['assets'][config['asset_bindings'][1]['manifest_id']]
        other=ArticulationTests().profile('F10');other['joint_ref']='{entity}_control_joint';background['scalar_joints']=[other]
        self.assertEqual(len(resolve_bindings(config,catalog)['assets']),2)
        other['geometry_refs']=[]
        with self.assertRaisesRegex(ValueError,'geometry'):resolve_bindings(config,catalog)
        other['geometry_refs']=['source:geometry@sha256'];config['initialization_parameters'][1]['joints']=[]
        with self.assertRaisesRegex(ValueError,'initialization'):resolve_bindings(config,catalog)

    def test_background_source_joint_cannot_be_omitted_from_scalar_declarations(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F09');background=catalog['assets'][config['asset_bindings'][1]['manifest_id']]
        background['native_binding']['joints'].append('{entity}_untyped_joint')
        with self.assertRaisesRegex(ValueError,'source scalar joint declarations'):resolve_bindings(config,catalog)

    def test_non_goal_scalar_on_same_fixture_can_use_another_mechanism(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F09');subject=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        passive=ArticulationTests().profile('F10');passive['joint_ref']='{entity}_passive_joint'
        subject['scalar_joints'].append(passive);subject['native_binding']['joints'].append('{entity}_passive_joint')
        config['initialization_parameters'][0]['joints'].append(dict(joint_ref='can_passive_joint',distribution='constant',range_rad_or_m=[0,0]))
        self.assertEqual(len(resolve_bindings(config,catalog)['assets']),2)

    def test_goal_subject_missing_or_wrong_source_mechanism_stays_rejected(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F09');subject=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        subject.pop('scalar_joints')
        with self.assertRaisesRegex(ValueError,'scalar'):resolve_bindings(config,catalog)
        config,catalog=self.fixture('F09');subject=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        wrong=ArticulationTests().profile('F10');wrong['joint_ref']='{entity}_control_joint';subject['scalar_joints']=[wrong]
        with self.assertRaisesRegex(ValueError,'mechanism'):resolve_bindings(config,catalog)

    def fixture(self,family):
        from tests.generator.test_config import fixture
        config,catalog=fixture('F03');task=config['definition'];task['family']=family
        condition=task['goal']['conditions'][0];condition.update(predicate='joint_in_state',target='can.control')
        structure=catalog['structures'][task['references'][0]['structure_id']]
        structure.update(family=family,predicates=['joint_in_state'])
        for asset in catalog['assets'].values():
            profile=ArticulationTests().profile(family);profile['joint_ref']='{entity}_control_joint'
            asset.update(native_kind='fixture',scalar_joints=[profile]);asset['native_binding']['joints']=['{entity}_control_joint']
        leaf=ArticulationTests().profile(family);leaf['joint_ref']='can_control_joint'
        catalog['profiles'][condition['profile_ref']].update(leaf)
        for p in config['initialization_parameters']:
            p['joints']=[dict(joint_ref=p['entity']+'_control_joint',distribution='constant',range_rad_or_m=[0,0])]
        return config,catalog
    def test_compile_real_joint_declarations_and_fixture_bddl(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        for family in ('F09','F10','F11a','F11b'):
            config,catalog=self.fixture(family)
            with tempfile.TemporaryDirectory() as tmp:
                manifest=build(config,Path(tmp)/'build',catalog)
                text=Path(next(x['path'] for x in manifest['native_files'] if x['path'].endswith('.bddl'))).read_text()
                self.assertIn('can - can',text.split('(:objects')[0])
    def test_wrong_mechanism_uninitialized_or_out_of_range_joint_rejected(self):
        from task_generator.config import resolve_bindings
        config,catalog=self.fixture('F11b');catalog['profiles'][config['definition']['goal']['conditions'][0]['profile_ref']]['mechanism']='hinged_door'
        with self.assertRaisesRegex(ValueError,'mechanism'):resolve_bindings(config,catalog)
        config,catalog=self.fixture('F09');config['initialization_parameters'][0]['joints']=[]
        with self.assertRaisesRegex(ValueError,'initialization'):resolve_bindings(config,catalog)
        config,catalog=self.fixture('F10');config['initialization_parameters'][0]['joints'][0]['range_rad_or_m']=[2,2]
        with self.assertRaisesRegex(ValueError,'limits'):resolve_bindings(config,catalog)

class ArticulatedIdentityTests(unittest.TestCase):
    def test_joint_alias_target_is_not_a_site_and_does_not_change_actual_binding(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        config,catalog=ArticulatedCompilerTests().fixture('F11a')
        other=copy.deepcopy(config);other['definition']['goal']['conditions'][0]['target']='can.display_knob'
        with tempfile.TemporaryDirectory() as tmp:
            first=build(config,Path(tmp)/'first',catalog);second=build(other,Path(tmp)/'second',catalog)
            self.assertEqual(first['task_fingerprint'],second['task_fingerprint'])
            text=(Path(tmp)/'first/task.bddl').read_text()
            self.assertIn('(JointInState can)',text)
            self.assertNotIn('(:target can)',text)

    def test_selecting_a_different_actual_source_joint_changes_identity(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        config,catalog=ArticulatedCompilerTests().fixture('F11a')
        asset=catalog['assets'][config['asset_bindings'][0]['manifest_id']]
        second=copy.deepcopy(asset['scalar_joints'][0]);second['joint_ref']='{entity}_aux_joint'
        asset['scalar_joints'].append(second);asset['native_binding']['joints'].append('{entity}_aux_joint')
        config['initialization_parameters'][0]['joints'].append(dict(joint_ref='can_aux_joint',distribution='constant',range_rad_or_m=[0,0]))
        other=copy.deepcopy(catalog);ref=config['definition']['goal']['conditions'][0]['profile_ref'];other['profiles'][ref]['joint_ref']='can_aux_joint'
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(build(config,Path(tmp)/'first',catalog)['task_fingerprint'],build(config,Path(tmp)/'second',other)['task_fingerprint'])

    def test_named_joint_prefix_rename_does_not_change_identity(self):
        import json
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        config,catalog=ArticulatedCompilerTests().fixture('F09')
        other=copy.deepcopy(config);other_catalog=copy.deepcopy(catalog)
        for e in other['definition']['entities']:
            if e['id']=='can':e['id']='payload'
        for r in other['definition']['references'][0]['role_bindings']:r['entities']=['payload' if e=='can' else e for e in r['entities']]
        for r in other['definition']['scene']['relations']:
            if r['subject']=='can':r['subject']='payload'
        c=other['definition']['goal']['conditions'][0];c['subject']='payload';c['target']='payload.control'
        for rows in (other['asset_bindings'],other['initialization_parameters']):
            for row in rows:
                if row['entity']=='can':row['entity']='payload'
                for joint in row.get('joints',[]):joint['joint_ref']=joint['joint_ref'].replace('can_','payload_')
        leaf=other_catalog['profiles'][c['profile_ref']];leaf['joint_ref']='payload_control_joint'
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build(config,Path(tmp)/'a',catalog)['task_fingerprint'],build(other,Path(tmp)/'b',other_catalog)['task_fingerprint'])
