"""Exact public XML geometry tests; these do not attest native execution."""
import copy,json,unittest
from pathlib import Path
FIXTURES=Path(__file__).parents[1]/'fixtures/placement_source'

class PlacementGeometryTests(unittest.TestCase):
    def source(self,name):return json.loads((FIXTURES/(name+'.json')).read_text())
    def test_original_physical_boxes_are_complete_and_source_locked(self):
        from task_generator.placement import source_boxes,collision_bounds
        for name,count in [('akita_black_bowl',40),('plate',10),('alphabet_soup',21),('basket',5)]:
            boxes=source_boxes(self.source(name));self.assertEqual(len(boxes),count)
            lo,hi=collision_bounds(boxes);self.assertTrue(all(a<b for a,b in zip(lo,hi)))
        row=self.source('basket');row['assembled_object_xml']=row['assembled_object_xml'].replace('0.00850','0.00001')
        with self.assertRaises(ValueError):source_boxes(row)
    def test_cavity_uses_real_floor_and_four_wall_halfspaces_not_source_site_box(self):
        from task_generator.placement import source_boxes,certify_basket_cavity
        boxes=source_boxes(self.source('basket'));certificate=certify_basket_cavity(boxes,floor='source_probe_g1',walls=['source_probe_g'+str(i) for i in range(2,6)],opening_lower=[-.06108,-.06108,.00236],opening_upper=[.06108,.06108,.14134],max_penetration_m=.001)
        self.assertGreater(certificate['lower_m'][2],.02)
        self.assertLessEqual(certificate['lower_m'][2],.02195,'wall projection must use adjacent cavity face, not opposite interior corners that invent an elevated floor')
        self.assertLessEqual(certificate['max_floor_contact_band_depth_m'],.001)
        self.assertEqual(certificate['physical_geom_names'],['source_probe_g'+str(i) for i in range(1,6)])
        self.assertEqual(certificate['scope'],'source_box_wall_halfspaces_with_bounded_floor_contact_band_not_outer_aabb')
    def test_missing_wall_or_solid_container_cannot_receive_cavity_certificate(self):
        from task_generator.placement import source_boxes,certify_basket_cavity
        boxes=source_boxes(self.source('basket'))
        args=dict(floor='source_probe_g1',walls=['source_probe_g'+str(i) for i in range(2,6)],opening_lower=[-.06108,-.06108,.00236],opening_upper=[.06108,.06108,.14134],max_penetration_m=.001)
        with self.assertRaises(ValueError):certify_basket_cavity(boxes[:-1],**args)
        solid=copy.deepcopy(boxes);solid[1]['center_m']=[0.,0.,.07];solid[1]['half_size_m']=[.07,.07,.07]
        with self.assertRaises(ValueError):certify_basket_cavity(solid,**args)

if __name__=='__main__':unittest.main()

class SourceRimGraspTests(unittest.TestCase):
    def test_rim_candidate_uses_explicit_real_wall_not_entire_bowl_width(self):
        from task_generator.placement import source_boxes,rim_grasp_candidate
        row=json.loads((FIXTURES/'akita_black_bowl.json').read_text());boxes=source_boxes(row)
        plan=rim_grasp_candidate(boxes,'source_probe_g30')
        self.assertGreater(plan['center_local_m'][0],.04)
        self.assertAlmostEqual(sum(x*x for x in plan['jaw_axis_local']),1.)
        self.assertEqual(plan['source_geom'],'source_probe_g30')
        with self.assertRaises(ValueError):rim_grasp_candidate(boxes,'missing')
        with self.assertRaises(ValueError):rim_grasp_candidate(boxes,'source_probe_g36')

class AttachedTargetTests(unittest.TestCase):
    def test_attached_targets_never_splice_recorded_object_or_finger_motion(self):
        from task_generator.placement import arm_only_target
        current=[0.,1.,2.,3.,4.];recorded=[9.,8.,7.,6.,5.]
        self.assertEqual(arm_only_target(current,recorded,[0,2]),[9.,1.,7.,3.,4.])
        self.assertEqual(current,[0.,1.,2.,3.,4.])
        for ids in ([0,0],[5],[-1],[True]):
            with self.assertRaises(ValueError):arm_only_target(current,recorded,ids)

class RecordedConfigurationInterpolationTests(unittest.TestCase):
    def test_free_quaternion_interpolation_is_shortest_unit_rotation(self):
        from task_generator.placement import interpolate_configuration
        a=[0.,0.,0.,1.,0.,0.,0.,.1];b=[1.,0.,0.,-1.,0.,0.,0.,.2]
        q=interpolate_configuration(a,b,.5,[3])
        self.assertEqual(q[:3],[.5,0.,0.]);self.assertEqual(q[3:7],[1.,0.,0.,0.]);self.assertAlmostEqual(q[-1],.15)
        with self.assertRaises(ValueError):interpolate_configuration(a,b,.5,[True])
        with self.assertRaises(ValueError):interpolate_configuration(a,b,1.2,[3])
