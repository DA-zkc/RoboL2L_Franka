"""Actual LIBERO floor/table and fixed-Panda installation lifecycle."""
import copy
import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires native MuJoCo and original SDK')
class NativeWorkspaceLifecycleTests(unittest.TestCase):
    def test_explicit_floor_mount_world_anchor_reset_reopen_and_default_table(self):
        import mujoco
        import numpy as np
        from tests.generator.test_articulated_bindings import ArticulatedCompilerTests
        from task_generator.compiler import build
        from task_proposer.artifacts import file_ref
        from runtime_plugins.tg_generated_env.native_domain import register_native_problem
        from runtime_plugins.tg_generated_env.native_workspace import verify_robot_mount
        from runtime_plugins.tg_generated_env import native_benchmark
        register_native_problem();package=native_benchmark().__name__.rsplit('.',1)[0]
        wrapper_type=importlib.import_module(package+'.envs').OffScreenRenderEnv
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/'robot-reference.xml';source.write_text('<mujoco><compiler angle="radian"/><worldbody><body name="source_fixed_robot" pos="0 0 1.8" euler="0 0 1.57"/></worldbody></mujoco>')
            arena=root/'floor.xml';arena.write_text('<mujoco><asset><mesh name="source_tetra" vertex="0 0 0 .04 0 0 0 .04 0 0 0 .04" face="0 2 1 0 1 3 0 3 2 1 2 3"/><hfield name="source_heightfield" nrow="2" ncol="2" size=".1 .1 .1 .05"/></asset><worldbody><light pos="0 0 3" dir="0 0 -1"/><geom name="source_ground" type="plane" size="3 3 .1" rgba=".4 .4 .4 1"/><geom name="source_mesh_obstacle" type="mesh" mesh="source_tetra" pos="-.6 .7 .2"/><geom name="source_hfield_obstacle" type="hfield" hfield="source_heightfield" pos="-.6 -.7 0"/><body name="source_obstacle" pos=".6 .7 .25"><geom name="unrelated_obstacle" type="box" size=".04 .03 .2" rgba=".2 .3 .7 1"/><geom name="source_visual" type="sphere" size=".01" pos="0 0 .3" contype="0" conaffinity="0" rgba=".8 .2 .4 1"/></body></worldbody></mujoco>')
            assetxml=root/'fixture.xml';assetxml.write_text('<mujoco><compiler angle="radian"/><asset/><worldbody><body name="envelope"><body name="root"><body name="lever"><joint name="angle" type="hinge" axis="0 0 1" limited="true" range="0 1.57"/><geom name="shape" type="box" size=".03 .02 .02" mass=".1"/></body><site name="default_site" pos="0 0 0"/></body><site name="bottom_site" pos="0 0 -.02"/><site name="top_site" pos="0 0 .02"/><site name="horizontal_radius_site" pos=".03 0 0"/></body></worldbody></mujoco>')
            config,catalog=ArticulatedCompilerTests().fixture('F11a');entity=config['definition']['goal']['conditions'][0]['subject']
            config['definition']['entities']=config['definition']['entities'][:1];config['asset_bindings']=config['asset_bindings'][:1];config['initialization_parameters']=config['initialization_parameters'][:1]
            binding=config['asset_bindings'][0];asset=catalog['assets'][binding['manifest_id']];digest=hashlib.sha256(assetxml.read_bytes()).hexdigest()
            category='tg_workspace_'+''.join(chr(ord('a')+int(c,16)) for c in digest[:12])
            asset.update(factory='serialized_mjcf',category=category,procedural_xml=file_ref(assetxml),source_hashes={str(assetxml):digest},source_refs=[str(assetxml)],native_kind='fixture',native_binding=dict(body='{entity}_root',joints=['{entity}_angle'],sites=['{entity}_default_site'],geoms=['{entity}_shape']),scalar_joints=[dict(joint_ref='{entity}_angle',joint_type='hinge',axis=[0,0,1],limits=[0,1.57],mechanism='rotary_knob',source_refs=[str(assetxml)],geometry_refs=['sha256:'+digest])])
            init=config['initialization_parameters'][0];init.update(position_m=[.2,.2,.2],rpy_rad=[0,0,0],position_radius_m=0,rotation_radius_rad=0,joints=[dict(joint_ref=entity+'_angle',distribution='constant',range_rad_or_m=[0,0])])
            ref=config['definition']['references'][0];ref['role_bindings']=[dict(role='device',entities=[entity])];catalog['structures'][ref['structure_id']]['roles']=['device']
            condition=config['definition']['goal']['conditions'][0];condition['target']=None
            catalog['profiles'][condition['profile_ref']].update(joint_ref=entity+'_angle',joint_type='hinge',axis=[0,0,1],limits=[0,1.57],mechanism='rotary_knob',target_interval=[.4,.8],state_label='on',require_released=False,source_refs=[str(assetxml)],geometry_refs=['sha256:'+digest])
            catalog['asset_roots']=[str(root)]
            config['definition']['scene']['relations']=[dict(kind='fixed_to',subject=entity,target='workspace.world')]
            workspace_ref=config['definition']['scene']['workspace_profile']
            catalog['profiles'][workspace_ref]['native_workspace']=dict(schema_version='fixed_panda_workspace_v1',anchor='workspace.world',arena=dict(type='floor',scene_xml=file_ref(arena)),robot_mount=dict(frame='robot_root_body',position_m=[0,0,1.8],rpy_rad=[0,0,1.57],source_frame=dict(xml_ref=file_ref(source),body_name='source_fixed_robot')),source_evidence=[file_ref(source),file_ref(arena)])
            config['workspace_parameters']=dict(mount_transform=dict(position_m=[.2,-.3,.1],rpy_rad=[0,0,.4]))
            folder=root/'floor-build';build(config,folder,catalog);descriptor=json.loads((folder/'native-task.json').read_text());expected=descriptor['workspace'];records=[]
            for _ in range(2):
                wrapper=wrapper_type(bddl_file_name=str(folder/'task.bddl'),camera_heights=32,camera_widths=32)
                try:
                    for seed in (1002,1003):
                        wrapper.seed(seed);wrapper.reset();env=wrapper.env;model=env.sim.model._model;data=env.sim.data._data
                        receipt=verify_robot_mount(model,data,env.robots[0].robot_model.root_body,expected)
                        self.assertTrue(receipt['fixed_base']);self.assertFalse(receipt['reachability_validated'])
                        np.testing.assert_allclose(receipt['actual_world_pose']['position_m'],[.2,-.3,1.9],rtol=0,atol=1e-12)
                        base=int(model.body(env.robots[0].robot_model.root_body).id);arm=int(model.body('robot0_link0').id)
                        self.assertEqual(int(model.body_parentid[arm]),base);self.assertEqual(int(model.body_jntnum[arm]),0)
                        np.testing.assert_allclose(data.xpos[base],data.xpos[arm],rtol=0,atol=1e-12)
                        np.testing.assert_allclose(data.xquat[base],data.xquat[arm],rtol=0,atol=1e-12)
                        self.assertEqual(mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_GEOM,'table_collision'),-1,'explicit floor must not secretly retain table geometry')
                        floor=int(model.geom('source_ground').id);self.assertEqual(int(model.geom_type[floor]),0);np.testing.assert_array_equal(model.geom_size[floor],[3,3,.1])
                        self.assertEqual(receipt['arena_geometry']['geoms_checked'],5)
                        obstacle=int(model.geom('unrelated_obstacle').id);np.testing.assert_allclose(data.geom_xpos[obstacle],[.6,.7,.25],rtol=0,atol=1e-12)
                        np.testing.assert_allclose(model.geom_rgba[obstacle],[.2,.3,.7,1],rtol=0,atol=1e-7)
                        visual=int(model.geom('source_visual').id);self.assertEqual(int(model.geom_contype[visual]),0)
                        saved=model.geom_size[obstacle].copy()
                        try:
                            model.geom_size[obstacle,0]+=.1
                            with self.assertRaisesRegex(ValueError,'arena geometry'):verify_robot_mount(model,data,env.robots[0].robot_model.root_body,expected)
                        finally:model.geom_size[obstacle]=saved
                        for name,field,address_field in (('source_mesh_obstacle','mesh_vert','mesh_vertadr'),('source_hfield_obstacle','hfield_data','hfield_adr')):
                            geom_id=int(model.geom(name).id);asset_id=int(model.geom_dataid[geom_id]);address=int(getattr(model,address_field)[asset_id]);array=getattr(model,field);original=array[address].copy();same_size=model.geom_size[geom_id].copy()
                            try:
                                array[address]+=.001
                                np.testing.assert_array_equal(model.geom_size[geom_id],same_size)
                                with self.assertRaisesRegex(ValueError,'arena geometry'):verify_robot_mount(model,data,env.robots[0].robot_model.root_body,expected)
                            finally:array[address]=original
                        self.assertTrue(all(row['satisfied'] for row in env.observe_generated_initial_relations()))
                        body=int(model.body(env.get_object(entity).root_body).id);np.testing.assert_allclose(model.body_pos[body],init['position_m'],atol=1e-12)
                        records.append(receipt['actual_world_pose'])
                finally:wrapper.close()
            self.assertTrue(all(row==records[0] for row in records),'actual reset/reopen must keep the fixed mount')
            # The exact same public compiler/runtime still takes the original
            # table path when the optional workspace record is absent.
            old=copy.deepcopy(config);old.pop('workspace_parameters');old['definition']['scene']['relations'][0]['target']='workspace.table'
            legacy=copy.deepcopy(catalog);legacy['profiles'][workspace_ref].pop('native_workspace');table=root/'table-build';build(old,table,legacy)
            wrapper=wrapper_type(bddl_file_name=str(table/'task.bddl'),camera_heights=32,camera_widths=32)
            try:
                wrapper.seed(1002);wrapper.reset();self.assertGreaterEqual(wrapper.env.sim.model.geom_name2id('table_collision'),0)
                self.assertIsNone(wrapper.env._tg_workspace_receipt)
            finally:wrapper.close()
