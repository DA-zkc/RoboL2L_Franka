import copy
import math
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET


class NativeWorkspaceTests(unittest.TestCase):
    def test_explicit_mount_selection_survives_source_resolution(self):
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile,workspace_robot_options
        self.assertEqual(workspace_robot_options(None),{})
        with tempfile.TemporaryDirectory() as d:
            for selection in (None,'default','RethinkMount'):
                p=self.profile(d);p['native_workspace']['robot_mount']['mount_type']=selection
                with patch('runtime_plugins.tg_generated_env.native_workspace.source_body_pose',return_value=dict(position_m=[0,0,1.8],quaternion_wxyz=[math.cos(1.57/2),0,0,math.sin(1.57/2)])):
                    result=validate_workspace_profile(p)
                self.assertIn('mount_type',result['robot_mount'])
                self.assertEqual(workspace_robot_options(result),{'mount_types':selection})
                self.assertEqual(result['robot_mount']['position_m'],[0.,0.,1.8])
                from runtime_plugins.tg_generated_env.native_workspace import configure_robot_mount
                env=SimpleNamespace(robot_configs=[{'mount_type':'default','controller_config':{'keep':True}}])
                configure_robot_mount(env,result)
                self.assertEqual(env.robot_configs,[{'mount_type':selection,'controller_config':{'keep':True}}])

    def setUp(self):
        mock=patch('runtime_plugins.tg_generated_env.native_workspace.source_arena_geometry',return_value=[])
        mock.start();self.addCleanup(mock.stop)
    def profile(self,root):
        from task_proposer.artifacts import file_ref
        source=Path(root)/'source.xml';source.write_text('<mujoco><worldbody><body name="source_robot" pos="0 0 1.8"/></worldbody></mujoco>')
        arena=Path(root)/'arena.xml';arena.write_text('<mujoco><worldbody><geom name="floor" type="plane" size="3 3 .1"/></worldbody></mujoco>')
        ref=file_ref(source);floor=file_ref(arena)
        return dict(source_refs=['source:declared'],native_workspace=dict(schema_version='fixed_panda_workspace_v1',anchor='workspace.world',arena=dict(type='floor',scene_xml=floor),robot_mount=dict(frame='robot_root_body',position_m=[0,0,1.8],rpy_rad=[0,0,1.57],source_frame=dict(xml_ref=ref,body_name='source_robot')),source_evidence=[ref,floor]))

    def test_explicit_source_workspace_moves_only_fixed_robot_root_and_legacy_is_noop(self):
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile,apply_robot_mount
        self.assertIsNone(validate_workspace_profile({'source_refs':['legacy']}))
        with tempfile.TemporaryDirectory() as d:
            profile=self.profile(d)
            with patch('runtime_plugins.tg_generated_env.native_workspace.source_body_pose',return_value=dict(position_m=[0,0,1.8],quaternion_wxyz=[math.cos(1.57/2),0,0,math.sin(1.57/2)])):
                config=validate_workspace_profile(profile)
            world=ET.fromstring('<worldbody><body name="robot0_base" pos="-1 0 0"><body name="arm"><joint name="joint0" type="hinge"/></body></body><body name="kitchen" pos="-.1 .75 0"/></worldbody>')
            robot=SimpleNamespace(worldbody=world,root_body='robot0_base',bottom_offset=[0,0,-.8])
            before=ET.tostring(world.find("body[@name='kitchen']"))
            apply_robot_mount(robot,config)
            self.assertEqual(list(map(float,world.find('body').get('pos').split())),[0.,0.,1.8])
            self.assertEqual(ET.tostring(world.find("body[@name='kitchen']")),before)
            self.assertEqual(len(world.findall('.//joint')),1)

    def test_source_hash_pose_mismatch_nonfinite_and_moving_base_are_rejected(self):
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile,apply_robot_mount
        with tempfile.TemporaryDirectory() as d:
            p=self.profile(d)
            with patch('runtime_plugins.tg_generated_env.native_workspace.source_body_pose',return_value=dict(position_m=[0,0,0],quaternion_wxyz=[1,0,0,0])):
                with self.assertRaisesRegex(ValueError,'source.*pose'):validate_workspace_profile(p)
            bad=copy.deepcopy(p);bad['native_workspace']['robot_mount']['position_m'][0]=float('nan')
            with self.assertRaisesRegex(ValueError,'finite'):validate_workspace_profile(bad)
            bad=copy.deepcopy(p);Path(bad['native_workspace']['source_evidence'][0]['path']).write_text('changed')
            with self.assertRaisesRegex(ValueError,'hash'):validate_workspace_profile(bad)
            world=ET.fromstring('<worldbody><body name="robot"><freejoint/></body></worldbody>')
            with self.assertRaisesRegex(ValueError,'fixed'):
                apply_robot_mount(SimpleNamespace(worldbody=world,root_body='robot'),p['native_workspace'])

    def test_mount_transform_is_free_finite_rigid_placement_and_does_not_move_assets(self):
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_profile
        with tempfile.TemporaryDirectory() as d:
            p=self.profile(d);original=copy.deepcopy(p)
            with patch('runtime_plugins.tg_generated_env.native_workspace.source_body_pose',return_value=dict(position_m=[0,0,1.8],quaternion_wxyz=[math.cos(1.57/2),0,0,math.sin(1.57/2)])):
                result=validate_workspace_profile(p,{'mount_transform':{'position_m':[2.,-3.,.4],'rpy_rad':[0.,0.,.6]}})
            self.assertEqual(result['robot_mount']['position_m'],[2.,-3.,2.2])
            self.assertEqual(result['asset_initialization_frame'],'world_no_automatic_transform')
            self.assertEqual(p,original)

    def test_resolved_contract_and_physical_identity_include_mount_parameters(self):
        from tests.outer.test_contracts import fixture
        from task_proposer.contracts import validate_document
        from task_proposer.identity import task_identity
        config=fixture('05-generator-resolved.json')['config'];before=task_identity(config['definition'],config)
        config['workspace_parameters']={'mount_transform':{'position_m':[0.,0.,.4],'rpy_rad':[0.,0.,.6]}}
        self.assertNotEqual(before['resolved_fingerprint'],task_identity(config['definition'],config)['resolved_fingerprint'],'different fixed mounts cannot share physical identity')
        validate_document('resolved_config_v1',config,allow_examples=True)

    def test_resolver_and_descriptor_carry_effective_workspace_and_snapshot_helper(self):
        from tests.generator.test_config import fixture
        from task_generator.config import resolve_bindings
        from task_generator.compiler import build
        import json
        config,catalog=fixture();effective={'anchor':'workspace.table','test_effective_mount':'validated'}
        with patch('runtime_plugins.tg_generated_env.native_workspace.validate_workspace_profile',return_value=effective) as validate:
            actual=resolve_bindings(config,catalog)
            self.assertEqual(actual.get('workspace'),effective,'resolved source workspace must enter runtime descriptor')
            with tempfile.TemporaryDirectory() as d:
                manifest=build(config,Path(d)/'build',catalog)
                descriptor=json.loads((Path(d)/'build/native-task.json').read_text())
                self.assertEqual(descriptor['workspace'],effective)
                checker=json.loads(Path(manifest['checker_implementation']['path']).read_text())
                self.assertTrue(any(row['path'].endswith('/native_workspace.py') for row in checker['implementations']))

    def test_source_xml_dependency_closure_requires_and_verifies_every_file(self):
        from runtime_plugins.tg_generated_env.native_workspace import validate_workspace_source_closure
        from task_proposer.artifacts import file_ref
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'meshes').mkdir()
            (root/'meshes/shape.stl').write_bytes(b'actual geometry')
            (root/'included.xml').write_text('<mujocoinclude><body name="fixed"/></mujocoinclude>')
            (root/'main.xml').write_text('<mujoco><compiler meshdir="meshes"/><asset><mesh name="shape" file="shape.stl"/></asset><worldbody><include file="included.xml"/></worldbody></mujoco>')
            main=file_ref(root/'main.xml');include=file_ref(root/'included.xml');mesh=file_ref(root/'meshes/shape.stl')
            with self.assertRaisesRegex(ValueError,'dependency.*evidence'):
                validate_workspace_source_closure([main], [main,include])
            self.assertEqual({r['path'] for r in validate_workspace_source_closure([main],[main,include,mesh])},{main['path'],include['path'],mesh['path']})
            (root/'meshes/shape.stl').write_bytes(b'changed geometry')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                validate_workspace_source_closure([main],[main,include,mesh])

    def test_source_floor_loader_uses_private_arena_factory_without_mutating_sdk(self):
        from runtime_plugins.tg_generated_env.native_workspace import load_source_workspace_model
        observed=[]
        class RobotParent:
            def _load_model(self):observed.append('robots')
        class SDK(RobotParent):
            def _load_model(self):
                super()._load_model()
                self.arena=EmptyArena(xml=self._arena_xml)
                observed.append('fixtures-and-task')
        # The compiled SDK function has its own global arena dependency. No
        # active SDK module/global may be changed while other jobs load scenes.
        original_globals=SDK._load_model.__globals__
        original_globals['EmptyArena']=lambda **kw: (_ for _ in ()).throw(AssertionError('legacy texture adapter called'))
        factory=original_globals['EmptyArena'];env=SDK();env._arena_xml='actual-source.xml'
        def arena(**kwargs):return dict(source=kwargs['xml'])
        try:
            load_source_workspace_model(env,SDK,arena_factory=arena)
            self.assertEqual(env.arena,{'source':'actual-source.xml'})
            self.assertEqual(observed,['robots','fixtures-and-task'])
            self.assertIs(original_globals['EmptyArena'],factory)
            from concurrent.futures import ThreadPoolExecutor
            def build(index):
                instance=SDK();instance._arena_xml='source-'+str(index)+'.xml'
                load_source_workspace_model(instance,SDK,arena_factory=arena)
                return instance.arena
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(build,range(10)))
            self.assertEqual(results,[{'source':'source-'+str(index)+'.xml'} for index in range(10)])
            self.assertIs(original_globals['EmptyArena'],factory)
            with self.assertRaisesRegex(AssertionError,'legacy texture'):
                env._load_model()
        finally:original_globals.pop('EmptyArena',None)

    def test_generator_projection_and_resolution_cite_selected_workspace_source(self):
        from tests.generator.test_catalog_projection import synthetic_ready_control
        from task_generator.catalog_projection import project_generator_inputs,record_sha256
        from tests.outer.test_resolution_domains import ResolutionDomainTests
        from task_proposer.bindings import validate_resolution
        n,a,t=synthetic_ready_control();ref=t['scene']['workspace_profile'];row=a['profiles'][ref];native=n['profiles'][row['native_ref']]
        workspace=dict(schema_version='fixed_panda_workspace_v1',anchor='workspace.world',public_source='fixture-only')
        native['native_workspace']=workspace;row['native_sha256']=record_sha256(native)
        projected=project_generator_inputs(t,n,a);self.assertEqual(projected['status'],'projected',projected)
        wrapper=next(p for p in projected['generator_inputs']['profiles'] if p['profile']['id']==ref)
        self.assertEqual(wrapper['profile'].get('parameters',{}).get('native_workspace'),workspace)
        inputs,value=ResolutionDomainTests().fixture();selected=inputs['approved_task']['scene']['workspace_profile']
        selected_wrapper=next(p for p in inputs['profiles'] if p['profile']['id']==selected)
        selected_wrapper['profile']['parameters']={'native_workspace':workspace}
        value['config']['workspace_parameters']={'mount_transform':{'position_m':[2.,-3.,.4],'rpy_rad':[0.,0.,.6]}}
        citation=dict(json_pointer='/workspace_parameters/mount_transform',source_ref=selected,kind='hard_profile',explanation='Finite rigid robot mount; assets remain in world coordinates.')
        value['config']['parameter_sources'].append(citation)
        validate_resolution(value,inputs)
        value['config']['parameter_sources'].pop()
        with self.assertRaisesRegex(ValueError,'workspace.*source'):validate_resolution(value,inputs)

    def test_arena_geometry_receipt_rejects_pose_size_or_collision_mutation(self):
        from runtime_plugins.tg_generated_env.native_workspace import verify_arena_geometry
        expected=[dict(name='ground',type=0,size=[3.,3.,.1],position_m=[0.,0.,0.],rotation_matrix=[1.,0.,0.,0.,1.,0.,0.,0.,1.],contype=1,conaffinity=1)]
        model=SimpleNamespace(ngeom=1,geom_type=[0],geom_size=[[3.,3.,.1]],geom_contype=[1],geom_conaffinity=[1],geom=lambda index:SimpleNamespace(name='ground'))
        data=SimpleNamespace(geom_xpos=[[0.,0.,0.]],geom_xmat=[[1.,0.,0.,0.,1.,0.,0.,0.,1.]])
        self.assertEqual(verify_arena_geometry(model,data,expected)['geoms_checked'],1)
        for mutation in ('size','position','mask'):
            bad_model=copy.deepcopy(model);bad_data=copy.deepcopy(data)
            if mutation=='size':bad_model.geom_size[0][0]=2
            if mutation=='position':bad_data.geom_xpos[0][2]=-.3
            if mutation=='mask':bad_model.geom_contype[0]=0
            with self.assertRaisesRegex(ValueError,'arena geometry'):verify_arena_geometry(bad_model,bad_data,expected)

    def test_arena_mesh_payload_detects_changed_shape_with_identical_bbox(self):
        from runtime_plugins.tg_generated_env.native_workspace import arena_geom_asset_payload
        base=SimpleNamespace(geom_type=[7],geom_dataid=[0],mesh_vertadr=[0],mesh_vertnum=[4],mesh_faceadr=[0],mesh_facenum=[4],mesh_vert=[[0.,0.,0.],[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]],mesh_face=[[0,1,2],[0,1,3],[0,2,3],[1,2,3]])
        original=arena_geom_asset_payload(base,0)
        changed=copy.deepcopy(base);changed.mesh_vert[0]=[.1,.1,.1]
        self.assertNotEqual(original,arena_geom_asset_payload(changed,0),'matching AABB does not establish mesh shape fidelity')
        hfield=SimpleNamespace(geom_type=[1],geom_dataid=[0],hfield_adr=[0],hfield_nrow=[2],hfield_ncol=[2],hfield_size=[[1.,1.,.2,.1]],hfield_data=[0.,1.,0.,1.])
        before=arena_geom_asset_payload(hfield,0);hfield.hfield_data[0]=.5
        self.assertNotEqual(before,arena_geom_asset_payload(hfield,0))
