"""Pure geometry contracts; these tests do not attest native physics."""
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import patch


class Values(list):
    def tolist(self):return list(self)


def scene(*,plane=True,plane_only=False):
    types=([0] if plane_only else [6,0] if plane else [6]);bodies=([2] if plane_only else [1,2] if plane else [1])
    model=SimpleNamespace(nbody=3,ngeom=len(types),body_parentid=[0,0,1],body_jntnum=[0,0,0],body_weldid=[0,0,0],body_mocapid=[-1,-1,-1],geom_bodyid=bodies,geom_type=types,geom_contype=[1]*len(types),geom_conaffinity=[1]*len(types),geom=lambda g:SimpleNamespace(name='source_'+str(g)))
    # A fixed plane has no finite collision AABB. Reading this sentinel as a
    # box would fail immediately rather than silently creating a huge extent.
    model.geom_aabb=[object() if kind==0 else [0.,0.,0.,.1,.2,.3] for kind in types]
    identity=[1.,0.,0.,0.,1.,0.,0.,0.,1.];sloped=[1.,0.,0.,0.,0.,1.,0.,-1.,0.]
    data=SimpleNamespace(geom_xpos=[[5.,6.,2.] if kind==0 else [1.,2.,3.] for kind in types],geom_xmat=[sloped if kind==0 else identity for kind in types],qpos=Values([0.]),qvel=Values([0.]),time=0.)
    return model,data


class FixedPlaneInventoryTests(unittest.TestCase):
    def test_snapshot_records_fixed_plane_without_claiming_a_whole_entity_box(self):
        from task_generator.native_context import NativeContext
        model,data=scene();ctx=NativeContext(config={},profiles={},bindings={'source':{'body_id':1}},model=model,data=data,entry=SimpleNamespace(_tg_bridge=SimpleNamespace(query=lambda:{'success':False})))
        # Native physics is a separate integration test. Keep this test about
        # the real snapshot/geometry path that previously raised on any plane.
        with patch('task_generator.physics.measure_native',return_value={'finite':True,'contacts':[]}):actual=ctx.snapshot()
        bound=actual['bounds']['source'];self.assertIsNone(bound['whole_asset_bounds'])
        self.assertEqual(bound['physical_geom_ids'],[0,1]);self.assertEqual(bound['extent_kind'],'fixed_planes_with_finite_components')
        self.assertEqual(actual['physics'],{'finite':True,'contacts':[]})

    def test_fixed_plane_inventory_uses_real_pose_and_complete_ownership_proof(self):
        from task_generator.geometry import body_collision_inventory,body_collision_bounds
        model,data=scene();before=copy.deepcopy((model.body_parentid,model.body_jntnum,model.body_weldid,model.body_mocapid,data.geom_xpos,data.geom_xmat))
        result=body_collision_inventory(model,data,1)
        self.assertEqual(result['physical_geom_ids'],[0,1]);self.assertEqual(result['finite_component_bounds']['geom_ids'],[0]);self.assertIsNone(result['whole_asset_bounds'])
        self.assertEqual(result['finite_component_bounds']['lower_m'],[.9,1.8,2.7]);self.assertEqual(result['finite_component_bounds']['upper_m'],[1.1,2.2,3.3])
        self.assertIn('finite_components_only',result['finite_component_bounds']['scope'])
        plane=result['fixed_planes'][0];self.assertEqual(plane['normal_world'],[0.,1.,0.]);self.assertEqual(plane['offset_m'],6.);self.assertEqual([x['body_id'] for x in plane['body_chain']],[2,1])
        self.assertEqual(plane['collision_masks'],[1,1]);self.assertEqual(result['unresolved_planes'],[])
        self.assertEqual((model.body_parentid,model.body_jntnum,model.body_weldid,model.body_mocapid,data.geom_xpos,data.geom_xmat),before)
        with self.assertRaisesRegex(ValueError,'unbounded or unsupported'):body_collision_bounds(model,data,1)

    def test_normal_finite_bounds_remain_exact_and_plane_only_has_no_fake_zero_box(self):
        from task_generator.geometry import body_collision_inventory,body_collision_bounds
        model,data=scene(plane=False);expected=dict(frame='world',lower_m=[.9,1.8,2.7],upper_m=[1.1,2.2,3.3],geom_ids=[0],scope='conservative_collision_bounds_not_cavity_or_grasp_proof')
        self.assertEqual(body_collision_bounds(model,data,1),expected)
        result=body_collision_inventory(model,data,1);self.assertEqual(result['whole_asset_bounds'],expected);self.assertEqual(result['extent_kind'],'finite')
        model,data=scene(plane_only=True);result=body_collision_inventory(model,data,1)
        self.assertIsNone(result['finite_component_bounds']);self.assertIsNone(result['whole_asset_bounds']);self.assertEqual(result['physical_geom_ids'],[0]);self.assertEqual(result['extent_kind'],'fixed_planes_only')

    def test_joint_mocap_nonworld_weld_and_missing_proof_never_classify_plane_as_fixed(self):
        from task_generator.geometry import body_collision_inventory
        for field,value in [('body_jntnum',[0,1,0]),('body_mocapid',[-1,0,-1]),('body_weldid',[0,0,2]),('body_mocapid',None)]:
            with self.subTest(field=field,value=value):
                model,data=scene()
                if value is None:delattr(model,field)
                else:setattr(model,field,value)
                result=body_collision_inventory(model,data,1)
                self.assertEqual(result['fixed_planes'],[]);self.assertEqual(len(result['unresolved_planes']),1);self.assertEqual(result['extent_kind'],'unresolved');self.assertIsNone(result['whole_asset_bounds'])

    def test_unsupported_geometry_is_listed_and_not_omitted_as_finite(self):
        from task_generator.geometry import body_collision_inventory
        model,data=scene(plane=False);model.geom_type[0]=1
        result=body_collision_inventory(model,data,1)
        self.assertEqual(result['physical_geom_ids'],[0]);self.assertEqual(result['unsupported_geom_ids'],[0]);self.assertIsNone(result['whole_asset_bounds']);self.assertIsNone(result['finite_component_bounds']);self.assertEqual(result['extent_kind'],'unresolved')
