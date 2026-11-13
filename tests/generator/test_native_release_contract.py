import unittest

class ReleaseContractTests(unittest.TestCase):
    def test_only_explicit_release_semantics_get_release_alternatives(self):
        from task_generator.native_release import release_semantics
        for predicate in ('on_released','inside_released','stack_stable'):
            self.assertTrue(release_semantics({'predicate':predicate}))
        for predicate in ('lifted_held','inserted','threaded','hung','joint_in_state','pushed_to_region'):
            self.assertFalse(release_semantics({'predicate':predicate}))
    def test_quaternion_match_normalizes_before_clamping_and_accepts_sign_equivalence(self):
        from task_generator.native_release import joint_values_match
        parameters={'position_tolerance_m':.002,'rotation_tolerance_rad':1e-6}
        for left,right in (([2.,0,0,0],[3.,0,0,0]),([.1,0,0,0],[-.2,0,0,0]),([.1,.2,.3,.4],[-.2,-.4,-.6,-.8])):
            self.assertTrue(joint_values_match(1,left,right,parameters))
        self.assertFalse(joint_values_match(1,[1,0,0,0],[0,1,0,0],parameters))
