"""Real native geometry/physics controls; no qualification is produced here."""
import importlib.util
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest


def observe_debug_context(context):
    """Entry for the diagnostic runner after opening its actual SDK context."""
    from task_generator.native_protocol import derive_workspace_bounds
    return dict(snapshot=context.snapshot(),root_position_workspace=derive_workspace_bounds(context,with_evidence=True),qualified=False)


@unittest.skipUnless(os.environ.get('RUN_MUJOCO_TESTS')=='1','requires actual MuJoCo')
class NativeFixedPlaneTests(unittest.TestCase):
    def scene(self,*,plane=True,plane_only=False):
        import mujoco
        robot='<body name="robot" pos="-.8 0 .6"><geom name="robot_geom" type="sphere" size=".03" contype="0" conaffinity="0"/></body>'
        finite='' if plane_only else '<geom name="source_box" type="box" size=".1 .1 .05" pos=".5 .5 .05"/>'
        ground='<body name="source_ground"><geom name="source_plane" type="plane" size="5 5 .1"/></body>' if plane else ''
        payload='<body name="payload" pos="0 0 .08"><freejoint name="payload_joint"/><geom name="payload_geom" type="box" size=".05 .05 .05" mass=".1"/></body>'
        xml='<mujoco><compiler angle="radian"/><worldbody>'+robot+'<body name="source">'+finite+ground+'</body>'+payload+'</worldbody></mujoco>'
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        return self.context(model,data),mujoco

    def context(self,model,data,bindings=None):
        from task_generator.native_context import NativeContext
        from runtime_plugins.tg_generated_env.native_domain import NativeGoalBridge
        bridge=NativeGoalBridge(dict(mode='simultaneous_terminal',checker_profile='verify:standalone_geometry_fixture',conditions=[dict(id='unmeasured',predicate='joint_in_state',subject='source',target=None,profile_ref='source')],order_edges=[],process_constraints=[]))
        entry=SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(body_name2id=lambda name:int(model.body(name).id))),robots=[SimpleNamespace(robot_model=SimpleNamespace(root_body='robot'))],_tg_bridge=bridge)
        bindings=bindings or {name:dict(body_id=int(model.body(name).id)) for name in ('source','payload')}
        return NativeContext(config={},profiles={},bindings=bindings,entry=entry,model=model,data=data)

    def test_fixed_plane_snapshot_workspace_and_penetration_keep_all_real_colliders(self):
        import numpy as np
        from task_generator.physics import judge_native
        from task_generator.native_protocol import derive_workspace_bounds
        from task_proposer.identity import canonical
        context,mujoco=self.scene();model=context.model;data=context.data
        spec=mujoco.mjtState.mjSTATE_INTEGRATION;state=np.empty(mujoco.mj_stateSize(model,spec));mujoco.mj_getState(model,data,state,spec)
        masks=model.geom_contype.copy(),model.geom_conaffinity.copy();types=model.geom_type.copy();count=int(model.ngeom)
        observed=observe_debug_context(context);inventory=observed['snapshot']['bounds']['source']
        self.assertEqual(inventory['extent_kind'],'fixed_planes_with_finite_components');self.assertIsNone(inventory['whole_asset_bounds'])
        self.assertEqual(len(inventory['physical_geom_ids']),2);self.assertEqual(len(inventory['fixed_planes']),1)
        parameters=dict(profile_ref='diagnostic_only',max_penetration_m=.003,max_revolute_violation_rad=1e-5,max_prismatic_violation_m=1e-5,workspace_bounds_m=observed['root_position_workspace']['bounds_m'])
        self.assertEqual(next(row['status'] for row in judge_native(observed['snapshot']['physics'],parameters) if row['check_id']=='penetration'),'pass')
        after=np.empty_like(state);mujoco.mj_getState(model,data,after,spec);np.testing.assert_array_equal(state,after)
        self.assertEqual(int(model.ngeom),count);np.testing.assert_array_equal(types,model.geom_type)
        np.testing.assert_array_equal(masks[0],model.geom_contype);np.testing.assert_array_equal(masks[1],model.geom_conaffinity)
        canonical(observed)  # Also rejects non-Python NumPy booleans/NaN.
        # The same native plane still detects a real payload penetration. No
        # inventory filter may alter native contacts or the original threshold.
        joint=int(model.joint('payload_joint').id);data.qpos[int(model.jnt_qposadr[joint])+2]=-.1;mujoco.mj_forward(model,data)
        negative=context.snapshot();self.assertEqual(next(row['status'] for row in judge_native(negative['physics'],parameters) if row['check_id']=='penetration'),'fail')
        plane=int(model.geom('source_plane').id)
        self.assertTrue(any(plane in row['geom_pair'] and row['penetration_m']>.003 for row in negative['physics']['contacts']))
        self.assertEqual(derive_workspace_bounds(context),derive_workspace_bounds(context,with_evidence=True)['bounds_m'])

    def test_normal_finite_tabletop_bounds_and_workspace_match_frozen_baseline(self):
        import mujoco
        from task_generator.geometry import body_collision_bounds
        from task_generator.native_protocol import derive_workspace_bounds
        xml='<mujoco><worldbody><geom name="table_collision" type="box" size=".5 .6 .025" pos="0 0 .875"/><body name="robot"><geom type="sphere" size=".1" contype="0" conaffinity="0"/></body><body name="source" pos=".1 .2 .93"><freejoint/><geom type="box" size=".02 .03 .03" mass=".1"/></body></worldbody></mujoco>'
        model=mujoco.MjModel.from_xml_string(xml);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        ctx=self.context(model,data,{'source':{'body_id':int(model.body('source').id)}})
        expected=body_collision_bounds(model,data,ctx.bindings['source']['body_id'])
        self.assertEqual(ctx.snapshot()['bounds']['source'],expected)
        measured=derive_workspace_bounds(ctx,with_evidence=True)
        self.assertEqual(measured['evidence']['plane_only_root_anchors_m'],{})
        self.assertEqual(measured['bounds_m'],derive_workspace_bounds(ctx))
        baseline=os.environ.get('TG_FIXED_PLANE_BASELINE_CODE')
        if baseline:
            path=Path(baseline)/'task_generator/native_protocol.py';spec=importlib.util.spec_from_file_location('fixed_plane_frozen_baseline_protocol',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            self.assertEqual(measured['bounds_m'],module.derive_workspace_bounds(ctx))

    def test_plane_only_uses_root_anchor_without_claiming_zero_volume(self):
        from task_generator.native_protocol import derive_workspace_bounds
        from task_proposer.identity import canonical
        context,_=self.scene(plane_only=True);context.bindings={'source':context.bindings['source']}
        observed=observe_debug_context(context);inventory=observed['snapshot']['bounds']['source']
        self.assertEqual(inventory['extent_kind'],'fixed_planes_only');self.assertIsNone(inventory['finite_component_bounds']);self.assertIsNone(inventory['whole_asset_bounds'])
        self.assertEqual(observed['root_position_workspace']['evidence']['plane_only_root_anchors_m'],{'source':[0.,0.,0.]})
        self.assertEqual(observed['root_position_workspace']['evidence']['finite_component_radius_m'],0.)
        self.assertEqual(derive_workspace_bounds(context),observed['root_position_workspace']['bounds_m']);canonical(observed)

    def test_moving_or_mocap_plane_is_not_silently_accepted_as_fixed(self):
        import mujoco
        from task_generator.geometry import body_collision_inventory
        from task_generator.native_protocol import derive_workspace_bounds
        robot='<body name="robot"><geom type="sphere" size=".03" contype="0" conaffinity="0"/></body>'
        for attachment in ('<joint type="hinge"/>','mocap'):
            with self.subTest(attachment=attachment):
                attribute=' mocap="true"' if attachment=='mocap' else ''
                joint='' if attachment=='mocap' else attachment+'<inertial pos="0 0 0" mass=".1" diaginertia=".1 .1 .1"/>'
                xml='<mujoco><worldbody>'+robot+'<body name="source"'+attribute+'>'+joint+'<geom type="plane" size="2 2 .1"/></body></worldbody></mujoco>'
                try:model=mujoco.MjModel.from_xml_string(xml)
                except ValueError as error:
                    # Some supported engine versions reject a moving plane at
                    # compilation; that is an explicit rejection, never pass.
                    self.assertRegex(str(error).lower(),'plane|static');continue
                data=mujoco.MjData(model);mujoco.mj_forward(model,data);body=int(model.body('source').id)
                inventory=body_collision_inventory(model,data,body);self.assertEqual(inventory['fixed_planes'],[]);self.assertTrue(inventory['unresolved_planes'])
                context=self.context(model,data,{'source':{'body_id':body}})
                with self.assertRaisesRegex(ValueError,'workspace geometry unresolved'):derive_workspace_bounds(context)

    @unittest.skipUnless(os.environ.get('TG_FIXED_PLANE_BUILD_REF'),'requires selected real completed source build')
    def test_actual_completed_source_export_preserves_all_geometry_and_strict_bounds(self):
        import mujoco
        import numpy as np
        from task_proposer.artifacts import file_ref,read_ref
        from task_generator.geometry import body_collision_inventory,body_collision_bounds
        from task_proposer.identity import canonical
        build_ref=file_ref(os.environ['TG_FIXED_PLANE_BUILD_REF']);build=read_ref(build_ref)
        refs=[r for r in build['native_files'] if '/native-model/' in r['path'] and r['path'].endswith('/model.xml')];self.assertEqual(len(refs),1)
        read_ref(refs[0],json_value=False);model=mujoco.MjModel.from_xml_path(refs[0]['path']);data=mujoco.MjData(model);mujoco.mj_forward(model,data)
        before=(model.geom_type.copy(),model.geom_contype.copy(),model.geom_conaffinity.copy(),model.body_pos.copy(),model.eq_data.copy(),data.qpos.copy());found=[]
        for binding in build['binding_map']:
            body=int(model.body(binding['body']).id);inventory=body_collision_inventory(model,data,body)
            expected={int(model.geom(name).id) for name in binding['geoms']}
            self.assertEqual(set(inventory['physical_geom_ids']),expected)
            if inventory['fixed_planes']:
                found.append(inventory);self.assertIsNone(inventory['whole_asset_bounds']);self.assertTrue(inventory['finite_component_bounds']);self.assertEqual(inventory['unresolved_planes'],[])
                with self.assertRaisesRegex(ValueError,'unbounded or unsupported'):body_collision_bounds(model,data,body)
        self.assertTrue(found,'selected real source build must actually contain its bound plane')
        for old,new in zip(before,(model.geom_type,model.geom_contype,model.geom_conaffinity,model.body_pos,model.eq_data,data.qpos)):np.testing.assert_array_equal(old,new)
        canonical(dict(build_ref=build_ref,model_ref=refs[0],inventories=found,qualified=False))
