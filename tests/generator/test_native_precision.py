import unittest
from task_generator.native_precision import precision_parameters


class NativePrecisionTests(unittest.TestCase):
    def test_measured_clearance_tightens_translation_and_contact_cap(self):
        original={'sweep_translation_step_m':.005,'max_penetration_m':.003,'sweep_rotation_step_rad':.03,'allowed_contact_depth_m':{'2:3':.002}}
        actual=precision_parameters(original,{'minimum_clearance_m':.0004},precision_pairs=[(0,1)],divisor=4,rotation_radius_m=.1)
        self.assertAlmostEqual(actual['sweep_translation_step_m'],.0001)
        self.assertAlmostEqual(actual['allowed_contact_depth_m']['0:1'],.0001)
        self.assertEqual(actual['allowed_contact_depth_m']['2:3'],.002)
        self.assertAlmostEqual(actual['sweep_rotation_step_rad'],.001)
        self.assertEqual(actual['max_penetration_m'],.003)
        self.assertEqual(original['sweep_translation_step_m'],.005)

    def test_nonpositive_clearance_is_not_a_positive_precision_certificate(self):
        for clearance in (0.,-.001,float('nan')):
            with self.assertRaises(ValueError):
                precision_parameters({'sweep_translation_step_m':.005,'max_penetration_m':.003},{'minimum_clearance_m':clearance},precision_pairs=[(0,1)],divisor=4)
