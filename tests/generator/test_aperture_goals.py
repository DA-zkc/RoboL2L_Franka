import unittest
from runtime_plugins.tg_generated_env.apertures import through_bore, aperture_goal_valid, validate_aperture_profile


class ApertureGeometryTests(unittest.TestCase):
    def profile(self,family='F07'):
        p=dict(aperture_role='target' if family=='F07' else 'subject',aperture_shape='rectangular',aperture_center_m=[0,0,0],aperture_rotation=[[1,0,0],[0,1,0],[0,0,1]],aperture_half_extents_m=[.01,.01],aperture_half_thickness_m=.005,wall_geoms=['ring_a','ring_b','ring_c','ring_d'],shaft_geom='needle',shaft_axis=1,min_axis_alignment=.98,min_through_m=.002,clearance_margin_m=.001,geometry_tolerance_m=1e-8,max_pair_penetration_m=.001,require_released=family!='F07',source_refs=['source@locked'],geometry_refs=['sourcegeometry@hash'])
        if family=='F06':p.update(seat_support_geom='table_collision',seat_tolerance_m=.002,seat_support_margin_m=0.,seat_min_up_dot=.99,stable_duration_s=.2,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02)
        if family=='F08':p.update(preassembled_evidence=['fixture-evidence-only'],min_load_fraction=.9,allowed_support_geoms=['needle'],stable_duration_s=.2,max_linear_speed_m_s=.01,max_angular_speed_rad_s=.02)
        return p
    def test_actual_through_not_center_distance(self):
        p=self.profile();validate_aperture_profile('F07',p)
        self.assertTrue(through_bore([0,0,-.03],[0,0,.03],[.002,.002],p))
        self.assertFalse(through_bore([0,0,-.003],[0,0,.003],[.002,.002],p))
        self.assertFalse(through_bore([.01,0,-.03],[.01,0,.03],[.002,.002],p))
        self.assertFalse(through_bore([0,0,.01],[0,0,.03],[.002,.002],p))
        self.assertFalse(through_bore([float('nan'),0,-.03],[0,0,.03],[.002,.002],p))
    def test_insert_thread_hang_have_distinct_semantics(self):
        for family in ('F06','F07','F08'):
            p=self.profile(family);validate_aperture_profile(family,p)
            kwargs=dict(through=True,released=True,seat_supported=True,hook_contact=True,load_fraction=1.,external_contact=False,penetration_m=0.,linear_speed_m_s=0.,angular_speed_rad_s=0.)
            self.assertTrue(aperture_goal_valid(family,p,**kwargs))
            if family=='F06':self.assertFalse(aperture_goal_valid(family,p,**dict(kwargs,seat_supported=False)))
            if family=='F07':self.assertTrue(aperture_goal_valid(family,p,**dict(kwargs,seat_supported=False,hook_contact=False,released=False)))
            if family=='F08':
                for change in (dict(hook_contact=False),dict(load_fraction=.1),dict(external_contact=True),dict(released=False)):
                    self.assertFalse(aperture_goal_valid(family,p,**dict(kwargs,**change)))
    def test_source_hole_geometry_and_hanging_release_are_mandatory(self):
        p=self.profile();p['geometry_refs']=[]
        with self.assertRaisesRegex(ValueError,'geometry'):validate_aperture_profile('F07',p)
        p=self.profile('F08');p['require_released']=False
        with self.assertRaisesRegex(ValueError,'release'):validate_aperture_profile('F08',p)

class ApertureCompilerTests(unittest.TestCase):
    def fixture(self,family):
        from tests.generator.test_config import fixture
        config,catalog=fixture('F03');task=config['definition'];task['family']=family;c=task['goal']['conditions'][0]
        c['predicate']={'F06':'inserted','F07':'threaded','F08':'hung'}[family]
        leaf=ApertureGeometryTests().profile(family);leaf['aperture_role']='target' if family=='F07' else 'subject'
        catalog['profiles'][c['profile_ref']].update(leaf)
        catalog['structures'][task['references'][0]['structure_id']].update(family=family,predicates=[c['predicate']])
        if family in ('F06','F08'):
            target=config['asset_bindings'][1]['manifest_id'];catalog['assets'][target]['native_kind']='fixture';catalog['assets'][target]['native_binding']['joints']=[]
        return config,catalog
    def test_three_distinct_compilable_leaf_contracts(self):
        import tempfile
        from pathlib import Path
        from task_generator.compiler import build
        for family in ('F06','F07','F08'):
            config,catalog=self.fixture(family)
            with tempfile.TemporaryDirectory() as tmp:self.assertEqual(build(config,Path(tmp)/'build',catalog)['schema_version'],'build_manifest_v1')

class SourcePolygonBoreTests(unittest.TestCase):
    def test_observed_face_semantics_cannot_expand_generic_void(self):
        p=ApertureGeometryTests().profile('F08');p['hanging_contact_semantics']='observed_parallel_inner_face_v1'
        with self.assertRaisesRegex(ValueError,'source polygon'):validate_aperture_profile('F08',p)
        p.update(aperture_shape='source_polygon',aperture_halfplanes=[[1,0,.01],[-1,0,.01],[0,1,.01],[0,-1,.01]])
        with self.assertRaisesRegex(ValueError,'zero clearance'):validate_aperture_profile('F08',p)
        p['clearance_margin_m']=0.;validate_aperture_profile('F08',p)
        p['hanging_contact_semantics']='arbitrary_soft_void'
        with self.assertRaisesRegex(ValueError,'contact semantics'):validate_aperture_profile('F08',p)
    def test_hanging_can_contact_actual_flat_inner_wall_outside_inscribed_circle(self):
        p=ApertureGeometryTests().profile('F08');p.update(aperture_shape='source_polygon',aperture_halfplanes=[[1,0,.01],[-1,0,.01],[0,1,.01],[0,-1,.01]],clearance_margin_m=0.)
        validate_aperture_profile('F08',p)
        self.assertTrue(through_bore([0,.008,-.03],[0,.008,.03],[.002,.002],p))
        self.assertFalse(through_bore([0,.009,-.03],[0,.009,.03],[.002,.002],p))

class InsertionRelationTests(unittest.TestCase):
    def test_actual_overlap_is_distinct_from_two_face_crossing(self):
        p=ApertureGeometryTests().profile('F06');p.update(aperture_relation='inserted_overlap',min_insertion_depth_m=.008,require_seat_support=True)
        validate_aperture_profile('F06',p)
        self.assertTrue(through_bore([0,0,-.004],[0,0,.03],[.002,.002],p))
        self.assertFalse(through_bore([0,0,0],[0,0,.03],[.002,.002],p))
        self.assertFalse(through_bore([.02,0,-.004],[.02,0,.03],[.002,.002],p))
        p['aperture_relation']='through'
        self.assertFalse(through_bore([0,0,-.004],[0,0,.03],[.002,.002],p))
    def test_seat_and_release_are_explicit_profile_conditions(self):
        p=ApertureGeometryTests().profile('F06');p.update(aperture_relation='inserted_overlap',min_insertion_depth_m=.008,require_seat_support=False,require_released=False)
        validate_aperture_profile('F06',p)
        self.assertTrue(aperture_goal_valid('F06',p,through=True,released=False,seat_supported=False,hook_contact=False,load_fraction=0,external_contact=False,penetration_m=0,linear_speed_m_s=0,angular_speed_rad_s=0))
    def test_thread_profile_cannot_be_silently_changed_to_insertion(self):
        p=ApertureGeometryTests().profile();p.update(aperture_relation='inserted_overlap',min_insertion_depth_m=.008)
        with self.assertRaisesRegex(ValueError,'relation'):validate_aperture_profile('F07',p)
    def test_source_profile_projection_derives_overlap_from_geometry_and_existing_tolerance(self):
        from task_generator.source_catalog import insertion_source_profile
        p=ApertureGeometryTests().profile('F06');p.update(enabled=True,calibration_status='calibrated',calibration_refs=['old-through-proof']);original=dict(p)
        result=insertion_source_profile(p)
        self.assertEqual(result['min_insertion_depth_m'],.008)
        self.assertEqual(result['aperture_relation'],'inserted_overlap')
        self.assertEqual(result['calibration_status'],'pending');self.assertEqual(result['calibration_refs'],[])
        self.assertEqual(result['max_pair_penetration_m'],p['max_pair_penetration_m'])
        self.assertEqual(p,original)
        p['seat_tolerance_m']=.1
        with self.assertRaisesRegex(ValueError,'overlap'):insertion_source_profile(p)
