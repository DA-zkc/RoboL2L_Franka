import unittest

class MechanismCandidateOrderTests(unittest.TestCase):
    def test_categories_and_source_geometries_take_turns_without_losing_metadata(self):
        from task_generator.mechanism_candidate_order import interleave_mechanism_candidates
        def item(name,geom,**extra):return dict(candidate_id=name,source_geom=geom,pose=dict(gripper_joint_values={'finger':[.02]},native_contact={'pad_geom_groups':[[1],[2]]}),**extra)
        contacts=[item('r'+str(i),'large',orientation_refinement_rad=.5) for i in range(100)]+[item('useful-refined','small',orientation_refinement_rad=.5)]+[item('surface','large',face_offset_fractions=[0,0])]
        grasps=[item('old-center','large'),item('old-small','small'),item('compound','whole',native_geometry_sampling={'kind':'compound_collision_envelope_center'}),item('interior','large',native_geometry_sampling={'kind':'box_interior_midpoints'})]
        result=interleave_mechanism_candidates(contacts,grasps)
        self.assertEqual([v['candidate_id'] for v in result[:4]],['old-center','compound','r0','surface'])
        self.assertLess(result.index(contacts[100]),8)
        self.assertEqual(sorted(map(id,result)),sorted(map(id,contacts+grasps)))
        self.assertIs(result[result.index(contacts[100])]['pose'],contacts[100]['pose'])
        self.assertEqual([v['candidate_id'] for v in result if v in contacts[:100]],['r'+str(i) for i in range(100)])

    def test_empty_categories_and_duplicate_occurrences_are_preserved(self):
        from task_generator.mechanism_candidate_order import interleave_mechanism_candidates
        candidate={'candidate_id':'same','source_geom':'g','pose':{}}
        self.assertEqual(interleave_mechanism_candidates([],[]),[])
        self.assertEqual(interleave_mechanism_candidates([],[candidate,candidate]),[candidate,candidate])

    def test_tilted_external_contacts_do_not_hide_original_contact_categories(self):
        from task_generator.mechanism_candidate_order import interleave_mechanism_candidates
        contacts=[dict(candidate_id='tilt'+str(i),source_geom='g',external_orientation_refinement_rad=.5,orientation_refinement_rad=.5) for i in range(50)]
        refined=dict(candidate_id='bilateral',source_geom='g',orientation_refinement_rad=.5)
        surface=dict(candidate_id='orthogonal',source_geom='g')
        result=interleave_mechanism_candidates(contacts+[refined,surface],[])
        self.assertEqual([row['candidate_id'] for row in result[:3]],['bilateral','orthogonal','tilt0'])
        self.assertEqual(sorted(map(id,result)),sorted(map(id,contacts+[refined,surface])))
