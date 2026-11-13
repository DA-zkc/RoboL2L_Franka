import copy
import unittest
from tests.integration.audit_lift_paths import evaluation_profile


class LiftPathEvaluationTests(unittest.TestCase):
    def fixture(self):
        return dict(profile_ref='verify:locked',max_penetration_m=.001,max_revolute_violation_rad=.0001,max_prismatic_violation_m=.0001,workspace_bounds_m=[[-1,-1,0],[1,1,2]],allowed_contact_depth_m={'1:3':.002,'2:3':.0015})

    def test_stricter_profile_is_used_without_changing_input_caps(self):
        caps=self.fixture();before=copy.deepcopy(caps);chosen=copy.deepcopy(caps)
        chosen['allowed_contact_depth_m']['1:3']=.0003
        self.assertEqual(evaluation_profile(caps,chosen),chosen)
        self.assertEqual(caps,before)

    def test_unobserved_pairs_keep_default_and_cannot_inherit_looser_caps(self):
        caps=self.fixture();chosen=copy.deepcopy(caps);chosen['allowed_contact_depth_m']={}
        self.assertEqual(evaluation_profile(caps,chosen)['allowed_contact_depth_m'],{})
        caps['allowed_contact_depth_m']['1:3']=.0005
        with self.assertRaises(ValueError): evaluation_profile(caps,chosen)

    def test_loosened_or_unbound_thresholds_are_rejected(self):
        for fault in ('default','known_pair','new_pair','joint','workspace','profile','nan','missing','extra'):
            with self.subTest(fault=fault):
                caps=self.fixture();chosen=copy.deepcopy(caps)
                if fault=='default': chosen['max_penetration_m']=.003
                if fault=='known_pair': chosen['allowed_contact_depth_m']['1:3']=.0021
                if fault=='new_pair': chosen['allowed_contact_depth_m']['5:6']=.0011
                if fault=='joint': chosen['max_prismatic_violation_m']=.001
                if fault=='workspace': chosen['workspace_bounds_m'][1][0]=2
                if fault=='profile': chosen['profile_ref']='invented'
                if fault=='nan': chosen['max_penetration_m']=float('nan')
                if fault=='missing': del chosen['allowed_contact_depth_m']
                if fault=='extra': chosen['target_nonrobot_pair_cap_m']=1
                with self.assertRaises(ValueError): evaluation_profile(caps,chosen)


if __name__=='__main__':unittest.main()
