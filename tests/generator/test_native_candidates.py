import unittest

class NativeCandidateTests(unittest.TestCase):
    def test_candidates_follow_real_geometry_without_fixed_object_count(self):
        from task_generator.native_candidates import box_pose_candidates
        identity=[[1,0,0],[0,1,0],[0,0,1]]
        box={'center_m':[.2,.3,.4],'half_size_m':[.01,.02,.03],'rotation':identity,'native_geom':'actual'}
        candidates=box_pose_candidates(box,max_jaw_width_m=.045,pad_offset_eef_m=[0,0,.01],eef_from_contact=identity,approach_distance_m=.05)
        self.assertTrue(candidates);self.assertTrue(all(c['object_width_m']<=.045 for c in candidates))
        self.assertTrue(all(c['scope']=='finite_native_geometry_candidate_not_grasp_proof' for c in candidates))
        shifted=dict(box,center_m=[.4,.3,.4])
        other=box_pose_candidates(shifted,max_jaw_width_m=.045,pad_offset_eef_m=[0,0,.01],eef_from_contact=identity,approach_distance_m=.05)
        self.assertAlmostEqual(other[0]['pose']['position_m'][0]-candidates[0]['pose']['position_m'][0],.2)

    def test_candidate_orientations_are_proper_and_not_one_top_down_pose(self):
        from task_generator.native_candidates import box_pose_candidates
        identity=[[1,0,0],[0,1,0],[0,0,1]]
        box={'center_m':[0,0,0],'half_size_m':[.01,.01,.01],'rotation':identity,'native_geom':'actual'}
        candidates=box_pose_candidates(box,max_jaw_width_m=.08,pad_offset_eef_m=[0,0,0],eef_from_contact=identity,approach_distance_m=.03)
        self.assertEqual(len(candidates),24)
        for candidate in candidates:
            r=candidate['pose']['rotation']
            determinant=r[0][0]*(r[1][1]*r[2][2]-r[1][2]*r[2][1])-r[0][1]*(r[1][0]*r[2][2]-r[1][2]*r[2][0])+r[0][2]*(r[1][0]*r[2][1]-r[1][1]*r[2][0])
            self.assertAlmostEqual(determinant,1)

    def test_pose_alternatives_share_one_reachable_collision_checked_witness(self):
        from task_generator.native_candidates import measure_pose_groups
        calls=[]
        def measure(pose):
            calls.append(pose['id'])
            return ({'status':'pass','iterations':1}, {'status':'pass' if pose['id']=='good' else 'unknown','samples_checked':2})
        result=measure_pose_groups([{'candidates':[{'id':'blocked'},{'id':'good'},{'id':'unused'}]}],measure)
        self.assertEqual(calls,['blocked','good']);self.assertEqual(result[0]['selected_index'],1)
        self.assertEqual(result[0]['pose']['id'],'good')

    def test_pose_alternative_search_miss_is_not_geometric_impossibility(self):
        from task_generator.native_candidates import measure_pose_groups
        result=measure_pose_groups([{'candidates':[{'id':'miss'}]}],lambda p:({'status':'unknown','iterations':4},{'status':'unknown','samples_checked':0}))
        self.assertIsNone(result[0]['selected_index']);self.assertEqual(result[0]['status'],'unknown')

    def test_separate_ik_and_path_successes_cannot_be_combined(self):
        from task_generator.native_candidates import measure_pose_groups
        def measure(pose):
            return ({'status':'pass' if pose['id']=='ik_only' else 'unknown','iterations':2}, {'status':'pass' if pose['id']=='path_only' else 'unknown','samples_checked':3})
        row=measure_pose_groups([{'candidates':[{'id':'ik_only'},{'id':'path_only'}]}],measure)[0]
        self.assertEqual(row['status'],'unknown');self.assertIsNone(row['selected_index']);self.assertEqual(len(row['attempts']),2)

    def test_frame_alignment_preserves_local_offset_and_samples_roll_without_world_axis_assumption(self):
        from task_generator.native_candidates import align_frame_candidates
        identity=[[1,0,0],[0,1,0],[0,0,1]];sideways=[[0,0,1],[1,0,0],[0,1,0]]
        rows=align_frame_candidates(body_position=[1,0,0],body_rotation=identity,source_position=[1,0,2],source_rotation=identity,target_position=[4,5,6],target_rotation=sideways,axial_offsets=[.2],rolls_rad=[0])
        pose=rows[0];self.assertEqual(pose['rotation'],sideways)
        self.assertAlmostEqual(pose['position_m'][0]+2,4.2)
        self.assertEqual(pose['position_m'][1:],[5,6])

    def test_frame_alignment_is_finite_candidate_not_a_collision_or_goal_certificate(self):
        from task_generator.native_candidates import align_frame_candidates
        identity=[[1,0,0],[0,1,0],[0,0,1]]
        rows=align_frame_candidates(body_position=[0,0,0],body_rotation=identity,source_position=[0,0,0],source_rotation=identity,target_position=[0,0,0],target_rotation=identity,axial_offsets=[0,.1],rolls_rad=[0,1.57])
        self.assertEqual(len(rows),4);self.assertTrue(all(r['scope']=='source_frame_alignment_candidate_not_goal_proof' for r in rows))

    def test_target_construction_orders_source_support_dependencies(self):
        from task_generator.native_candidates import condition_dependency_order
        a={'id':'a_on_b','subject':'a','target':'b'};b={'id':'b_on_c','subject':'b','target':'c'}
        self.assertEqual([c['id'] for c in condition_dependency_order([a,b])],['b_on_c','a_on_b'])
        with self.assertRaisesRegex(ValueError,'cyclic'):
            condition_dependency_order([a,{'id':'b_on_a','subject':'b','target':'a'}])

    def test_aperture_oracle_preserves_rectangular_cross_section(self):
        from task_generator.oracle_checks import evaluate_geometry
        measured={'source_certificate':'actual-source-ref','bore_measurement':{'a':[0,0,-.2],'b':[0,0,.2],'radial_half_extents':[.09,.01],'profile':{'aperture_shape':'rectangular','aperture_half_extents_m':[.1,.02],'aperture_half_thickness_m':.01,'min_axis_alignment':.99,'min_through_m':.01,'clearance_margin_m':0},'cross_section':{'kind':'box','axes':[[1,0],[0,1]],'sizes':[.09,.01]}}}
        self.assertEqual(evaluate_geometry('fit',measured)['status'],'pass')
        measured['bore_measurement']['cross_section']['sizes'][1]=.03
        self.assertEqual(evaluate_geometry('fit',measured)['status'],'fail')

    def test_hold_speeds_use_final_window_but_drift_is_checked_throughout(self):
        from task_generator.physics import judge_stability_samples
        limits={'duration_s':1.,'settled_window_s':.2,'max_displacement_m':.01,'max_rotation_rad':.1,'max_linear_speed_m_s':.02,'max_angular_speed_rad_s':.2}
        first={'elapsed_s':.1,'displacement_m':.001,'rotation_rad':0,'linear_speed_m_s':.1,'angular_speed_rad_s':0};last=dict(first,elapsed_s=1.,linear_speed_m_s=0)
        self.assertTrue(judge_stability_samples([first,last],limits))
        self.assertFalse(judge_stability_samples([dict(first,displacement_m=.02),last],limits))

    def test_pair_depth_caps_tighten_features_and_precision_without_blanket_table_exclusion(self):
        from task_generator.native_protocol import pair_depth_cap
        self.assertEqual(pair_depth_cap(robot_pair=True,first_feature_m=.01,second_feature_m=.02),.003)
        self.assertAlmostEqual(pair_depth_cap(robot_pair=False,first_feature_m=.01,second_feature_m=.02),.0005)
        self.assertAlmostEqual(pair_depth_cap(robot_pair=True,first_feature_m=.01,second_feature_m=.02,clearance_m=.0004),.0001)

    def test_measured_functional_clearance_uses_actual_rectangular_axes(self):
        from task_generator.native_candidates import functional_clearance
        frame={'position_m':[0,0,0],'rotation':[[1,0,0],[0,1,0],[0,0,1]]}
        records=[{'kind':'bore','frame':frame,'dimensions':{'shape':'rectangular','half_extents_m':[.1,.02],'half_thickness_m':.01}}, {'kind':'shaft','frame':frame,'dimensions':{'half_length_m':.2,'cross_section':{'kind':'rectangle','half_extents_m':[.09,.01]}}}]
        measured=functional_clearance(records)
        self.assertAlmostEqual(measured['minimum_clearance_m'],.01)

    def test_axial_support_intersection_uses_actual_frame_and_body_extent(self):
        from task_generator.native_candidates import axial_support_offset
        self.assertAlmostEqual(axial_support_offset([.15,0,.95],[0,0,1],[0,0,.9],[0,0,1],-.01),-.04)
        self.assertAlmostEqual(axial_support_offset([.95,0,.15],[-1,0,0],[.9,0,0],[1,0,0],-.01),.04)
        self.assertIsNone(axial_support_offset([0,0,0],[1,0,0],[0,0,.9],[0,0,1],-.01))

    def test_unsigned_functional_axis_keeps_both_legal_orientations(self):
        from task_generator.native_candidates import align_frame_candidates
        from runtime_plugins.tg_generated_env.apertures import through_bore
        identity=[[1,0,0],[0,1,0],[0,0,1]]
        rows=align_frame_candidates(body_position=[0,0,0],body_rotation=identity,source_position=[0,0,0],source_rotation=identity,target_position=[0,0,0],target_rotation=identity,axial_offsets=[0.],rolls_rad=[0.],axis_signs=[1,-1])
        self.assertEqual([r['axis_sign'] for r in rows],[1,-1])
        self.assertEqual(rows[0]['rotation'],identity)
        profile=dict(aperture_shape='rectangular',aperture_half_extents_m=[.02,.02],aperture_half_thickness_m=.01,min_axis_alignment=.99,min_through_m=.001,clearance_margin_m=0)
        for row in rows:
            axis=[r[2] for r in row['rotation']]
            self.assertTrue(through_bore([-.1*x for x in axis],[.1*x for x in axis],[.005,.005],profile))
