import copy
import json
from pathlib import Path
import tempfile
import unittest
from task_generator.compiler import build
from task_generator.config import resolve_bindings
from runtime_plugins.tg_generated_env.native_domain import sample_initialization, NativeGoalBridge


def fixture(family='F03'):
    config=json.loads(Path('tests/fixtures/outer/05-generator-resolved.json').read_text())['config']
    config['example_only']=False;config['definition']['example_only']=False
    task=config['definition'];task['family']=family
    task['goal']['conditions'][0]['predicate']={'F01':'lifted_held','F02':'on_released','F03':'inside_released'}[family]
    if family=='F01':task['goal']['conditions'][0]['target']=None
    assets={b['manifest_id']:dict(asset_ref=b['asset_ref'],category=b['entity'],source_refs=['source@locked'],status='enabled',units='m_kg_s',source_hashes={'source.xml':'a'*64},collision_geometry=True,runtime_compatible=True,calibration_status='calibrated',calibration_refs=['test-fixture-only'],native_binding=dict(body='{entity}_main',joints=['{entity}_joint0'],sites=[],geoms=['{entity}_g1'])) for b in config['asset_bindings']}
    # The fixture's named interior is an explicit native site, never an
    # undeclared alias silently broadened to the whole basket.
    for asset in assets.values():
        asset['native_binding']['sites']=['{entity}_interior']
        asset['native_parts']={'interior':dict(kind='site',name='{entity}_interior'),'surface':dict(kind='body',name='{entity}_main')}
    profiles={ref:dict(source_refs=['source@locked']) for ref in [task['runtime_profile'],task['verification_profile'],task['goal']['checker_profile'],task['scene']['workspace_profile'],task['initialization']['profile_ref']]}
    profiles[task['goal']['conditions'][0]['profile_ref']]=dict(source_refs=['source@locked'],lift_clearance_m=.04,support_height_m=.9,cavity_lower_m=[-.1,-.1,0],cavity_upper_m=[.1,.1,.1],max_penetration_m=.001)
    for profile in profiles.values():profile.update(calibration_status='calibrated',calibration_refs=['test-fixture-only'])
    structures={task['references'][0]['structure_id']:dict(family=family,roles=['can','basket'],predicates=[task['goal']['conditions'][0]['predicate']],source_refs=['source@locked'],max_conditions=1)}
    return config,dict(assets=assets,profiles=profiles,structures=structures,runtime_lock=dict(mujoco='3.3.0',robot='MountedPanda'))


class CompilerTests(unittest.TestCase):
    def test_checker_snapshot_includes_physical_geom_metadata_implementation(self):
        config,catalog=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            manifest=build(config,Path(tmp)/'build',catalog)
            checker=json.loads(Path(manifest['checker_implementation']['path']).read_text())
            self.assertTrue(any(row['path'].endswith('/procedural_asset.py') for row in checker['implementations']))

    def test_repeated_source_category_is_one_bddl_typed_declaration(self):
        config,catalog=fixture('F02')
        for asset in catalog['assets'].values():asset['category']='same_source_box'
        with tempfile.TemporaryDirectory() as tmp:
            build(config,Path(tmp)/'build',catalog);text=(Path(tmp)/'build/task.bddl').read_text()
        declarations=[line.strip() for line in text.splitlines() if ' - same_source_box' in line]
        self.assertEqual(declarations,['can basket - same_source_box'])

    def test_bddl_language_cannot_open_a_comment_or_inject_syntax(self):
        config,catalog=fixture();config['definition']['instruction']='Turn the knob; keep holding.\n(then release)'
        with tempfile.TemporaryDirectory() as tmp:
            build(config,Path(tmp)/'build',catalog)
            text=(Path(tmp)/'build/task.bddl').read_text()
        language=next(line for line in text.splitlines() if '(:language' in line)
        self.assertNotIn(';',language)
        self.assertIn('Turn the knob keep holding. then release',language)
        self.assertEqual(text.count('('),text.count(')'))

    def test_source_constructor_closure_and_inspection_pose_are_provenance(self):
        from task_generator.compiler import physical_identity
        config,catalog=fixture();before=physical_identity(config,resolve_bindings(config,catalog),catalog)
        asset=next(iter(catalog['assets'].values()))
        asset['source_definition_closure']=[dict(path='/readonly/source.py',sha256='f'*64)]
        asset['source_native_pose']=dict(position_m=[9.,8.,7.],quaternion_wxyz=[1.,0.,0.,0.])
        self.assertEqual(before,physical_identity(config,resolve_bindings(config,catalog),catalog))

    def test_build_three_families_and_preserve_definition(self):
        for family in ('F01','F02','F03'):
            config,catalog=fixture(family);before=copy.deepcopy(config)
            with tempfile.TemporaryDirectory() as tmp:
                out=build(config,Path(tmp)/'build',catalog)
                self.assertEqual(config,before)
                self.assertEqual(json.loads(Path(out['config']['path']).read_text()),config)
                text=Path(next(x['path'] for x in out['native_files'] if x['path'].endswith('.bddl'))).read_text()
                self.assertIn('tg_generated_tabletop',text)
                self.assertEqual(out['binding_map'][0]['body'],'can_main')
                with self.assertRaises(ValueError):build(config,Path(tmp)/'build',catalog)
    def test_reject_unsupported(self):
        config,catalog=fixture();config['definition']['goal']['conditions'][0]['predicate']='source_event'
        with self.assertRaisesRegex(ValueError,'unsupported'):resolve_bindings(config,catalog)
    def test_reject_explicitly_disabled_asset(self):
        config,catalog=fixture();next(iter(catalog['assets'].values()))['status']='disabled'
        with self.assertRaisesRegex(ValueError,'enabled'):resolve_bindings(config,catalog)
    def test_disk_sampler(self):
        config,_=fixture();params=config['initialization_parameters'];params[0]['position_radius_m']=.05
        import random,math
        self.assertEqual(sample_initialization(params,random.Random(11)),sample_initialization(params,random.Random(11)))
        points=[sample_initialization(params,random.Random(i))[0] for i in range(500)]
        radii=[math.hypot(p['position_m'][0]-params[0]['position_m'][0],p['position_m'][1]-params[0]['position_m'][1]) for p in points]
        self.assertLessEqual(max(radii),.05);self.assertGreater(max(radii),.049)
        self.assertAlmostEqual(sum(r*r for r in radii)/len(radii),.05**2/2,delta=.00015)
    def test_query_pure_and_reset_clears(self):
        config,_=fixture();bridge=NativeGoalBridge(config['definition']['goal'])
        self.assertFalse(bridge.query()['success']);bridge.observe({'g1':True});before=bridge.tracker.frame
        self.assertTrue(bridge.query()['success']);self.assertTrue(bridge.query()['success']);self.assertEqual(before,bridge.tracker.frame)
        bridge.reset();self.assertFalse(bridge.query()['success'])

class NativeLeafTests(unittest.TestCase):
    def test_release_and_true_containment(self):
        from runtime_plugins.tg_generated_env.native_domain import evaluate_leaf
        p=dict(max_penetration_m=.001,lift_clearance_m=.04,support_height_m=.9)
        self.assertTrue(evaluate_leaf('lifted_held',grasped=True,gripper_contact=True,bottom_height_m=.95,profile=p))
        self.assertFalse(evaluate_leaf('lifted_held',grasped=False,gripper_contact=False,bottom_height_m=.95,profile=p))
        for predicate,kwargs in [('on_released',dict(source_on=True)),('inside_released',dict(source_in=True,contained=True))]:
            self.assertTrue(evaluate_leaf(predicate,grasped=False,gripper_contact=False,profile=p,**kwargs))
            self.assertFalse(evaluate_leaf(predicate,grasped=True,gripper_contact=True,profile=p,**kwargs))
            self.assertFalse(evaluate_leaf(predicate,grasped=False,gripper_contact=True,profile=p,**kwargs))
        self.assertFalse(evaluate_leaf('inside_released',grasped=False,gripper_contact=False,source_in=True,contained=False,profile=p))
        self.assertFalse(evaluate_leaf('inside_released',grasped=False,gripper_contact=False,source_in=True,contained=True,penetration_m=.002,profile=p))

class CalibrationModeTests(unittest.TestCase):
    def test_calibration_is_explicit_and_keeps_candidate_status(self):
        config,catalog=fixture()
        for a in catalog['assets'].values():
            a.update(status='candidate_only',units='m_kg_s',source_hashes={'source.xml':'a'*64},collision_geometry=True,runtime_compatible=True,pending_calibration_reason='positive/bad native cases pending')
        with tempfile.TemporaryDirectory() as tmp:
            manifest=build(config,Path(tmp)/'candidate',catalog,mode='calibration')
            descriptor=json.loads(Path(tmp,'candidate/native-task.json').read_text())
            self.assertTrue(descriptor['calibration_only'])
            self.assertTrue(all(a['status']=='candidate_only' for a in descriptor['assets']))
            self.assertEqual(manifest['schema_version'],'build_manifest_v1')
        next(iter(catalog['assets'].values()))['units']='unknown'
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'physical'):build(config,Path(tmp)/'bad',catalog,mode='calibration')

class NativeGeometryProfileTests(unittest.TestCase):
    def test_bad_cavity_and_nonpositive_lift_are_rejected(self):
        config,catalog=fixture();p=catalog['profiles'][config['definition']['goal']['conditions'][0]['profile_ref']]
        p['cavity_upper_m']=p['cavity_lower_m']
        with self.assertRaisesRegex(ValueError,'cavity'):resolve_bindings(config,catalog)
        config,catalog=fixture('F01');catalog['profiles'][config['definition']['goal']['conditions'][0]['profile_ref']]['lift_clearance_m']=0
        with self.assertRaisesRegex(ValueError,'clearance'):resolve_bindings(config,catalog)
    def test_undeclared_distribution_is_rejected(self):
        config,catalog=fixture();config['definition']['initialization']['allowed_vary']=[]
        with self.assertRaisesRegex(ValueError,'variation'):resolve_bindings(config,catalog)

class PhysicalIdentityTests(unittest.TestCase):
    def test_artifact_proof_paths_and_catalog_aliases_do_not_change_identity(self):
        config,catalog=fixture();other=copy.deepcopy(catalog)
        for asset in other['assets'].values():
            asset['source_hashes']={'/different/source/path.xml':next(iter(asset['source_hashes'].values()))}
            asset['calibration_refs']=['/different/proof/location.json'];asset['source_refs']=['source-display-alias']
            asset['display_name']='renamed display'
        for profile in other['profiles'].values():
            profile['calibration_refs']=['/other/proof.json'];profile['source_refs']=['source-display-alias']
        with tempfile.TemporaryDirectory() as tmp:
            a=build(config,Path(tmp)/'one',catalog);b=build(config,Path(tmp)/'two',other)
            self.assertEqual(a['task_fingerprint'],b['task_fingerprint'])
    def test_source_content_or_goal_geometry_change_changes_identity(self):
        config,catalog=fixture();other=copy.deepcopy(catalog)
        other['profiles'][config['definition']['goal']['conditions'][0]['profile_ref']]['cavity_upper_m'][0]=.11
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(build(config,Path(tmp)/'one',catalog)['task_fingerprint'],build(config,Path(tmp)/'two',other)['task_fingerprint'])
    def test_entity_rename_is_not_new_physical_task(self):
        config,catalog=fixture()
        renamed=copy.deepcopy(config);renamed_catalog=copy.deepcopy(catalog)
        names={'can':'payload','basket':'receptacle'}
        task=renamed['definition']
        for e in task['entities']:e['id']=names[e['id']]
        for r in task['references'][0]['role_bindings']:r['entities']=[names[e] for e in r['entities']]
        for r in task['scene']['relations']:r['subject']=names[r['subject']]
        for c in task['goal']['conditions']:
            c['subject']=names[c['subject']]
            if c['target']:
                head,sep,tail=c['target'].partition('.');c['target']=names[head]+sep+tail
        for rows in (renamed['asset_bindings'],renamed['initialization_parameters']):
            for row in rows:row['entity']=names[row['entity']]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(build(config,Path(tmp)/'one',catalog)['task_fingerprint'],build(renamed,Path(tmp)/'two',renamed_catalog)['task_fingerprint'])

class ProceduralIdentityTests(unittest.TestCase):
    def test_same_asset_in_two_export_roots_and_destinations(self):
        import hashlib
        config,catalog=fixture('F01')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);outputs=[]
            for label in ('source-a','source-b'):
                folder=root/label;folder.mkdir();mesh=folder/'mesh.bin';mesh.write_bytes(b'same actual mesh bytes')
                xml=folder/'source.xml';xml.write_text('<mujoco><asset><mesh name="shape" file="'+str(mesh)+'"/></asset><worldbody><body name="main"/></worldbody></mujoco>')
                copied=copy.deepcopy(catalog);copied['asset_roots']=[str(folder)]
                for asset in copied['assets'].values():
                    asset.update(factory='serialized_mjcf',procedural_xml=dict(path=str(xml),sha256=hashlib.sha256(xml.read_bytes()).hexdigest()),source_hashes={str(xml):hashlib.sha256(xml.read_bytes()).hexdigest(),str(mesh):hashlib.sha256(mesh.read_bytes()).hexdigest()})
                outputs.append(build(config,root/('build-'+label),copied)['task_fingerprint'])
            self.assertEqual(*outputs)
