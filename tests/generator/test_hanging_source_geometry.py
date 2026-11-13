import unittest


class HangingSourceFacesTests(unittest.TestCase):
    def test_bearing_overlap_requires_actual_two_faces_contact_midpoint_and_normal(self):
        from runtime_plugins.tg_generated_env.apertures import observed_inner_face_overlap
        depth=9.267685772814272e-6
        proof=dict(wall_face_point=[0.,0.,0.],shaft_face_point=[0.,0.,2*depth],contact_point=[0.,0.,depth],inner_normal=[0.,0.,-1.],wall_to_shaft_normal=[0.,0.,-1.],signed_dist_m=-depth,normal_force_n=.4368,upward_force_n=.4368,max_depth_m=.001,tolerance_m=1e-8)
        self.assertAlmostEqual(observed_inner_face_overlap(**proof),2*depth)
        for change in (dict(wall_to_shaft_normal=[0.,0.,1.]),dict(upward_force_n=0.),dict(contact_point=[0.,0.,-depth]),dict(signed_dist_m=-.0005),dict(shaft_face_point=[0.,0.,.002]),dict(contact_point=[float('nan'),0.,0.])):
            self.assertIsNone(observed_inner_face_overlap(**dict(proof,**change)))

    def fixture(self):
        identity=[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]
        bore=dict(aperture_center_m=[0.,0.,0.],aperture_rotation=identity,aperture_half_thickness_m=.003,wall_geoms=['left','right','front','back'])
        geoms={name:dict(type=6,position_m=position,rotation=identity,size=size) for name,position,size in [('left',[-.012,0.,0.],[.002,.02,.003]),('right',[.012,0.,0.],[.002,.02,.003]),('front',[0.,-.012,0.],[.02,.002,.003]),('back',[0.,.012,0.],[.02,.002,.003])]}
        return bore,geoms

    def test_inner_faces_come_from_named_source_box_frames(self):
        from tests.integration.hanging_source_geometry import source_bore_halfplanes
        bore,geoms=self.fixture();planes=source_bore_halfplanes(bore,geoms)
        self.assertEqual(len(planes),4)
        self.assertEqual({(row[0],row[1]) for row in planes},{(-1.,0.),(1.,0.),(0.,-1.),(0.,1.)})
        for row in planes:self.assertAlmostEqual(row[2],.01)

    def test_filled_or_non_box_wall_is_rejected(self):
        from tests.integration.hanging_source_geometry import source_bore_halfplanes
        for change in ('filled','non_box','thickness'):
            bore,geoms=self.fixture()
            if change=='filled':geoms['left']['position_m']=[0.,0.,0.]
            if change=='non_box':geoms['left']['type']=5
            if change=='thickness':geoms['left']['size'][2]=.004
            with self.assertRaises(ValueError):source_bore_halfplanes(bore,geoms)
