import math
import unittest
from task_generator.physics import judge_stability_samples
from task_generator.native_protocol import default_protocol


class InitialHoldJitterTests(unittest.TestCase):
    def samples(self, **changes):
        rows = [dict(elapsed_s=t, displacement_m=.0002, rotation_rad=.002,
                     linear_speed_m_s=.027, angular_speed_rad_s=.35)
                for t in (.1, .5, .9, 1.)]
        for row in rows:
            row.update(changes)
        return rows

    def test_bounded_contact_jitter_is_acceptable_only_for_initial_hold(self):
        protocol = default_protocol()
        self.assertTrue(judge_stability_samples(self.samples(), protocol['initial_hold_probe']))
        self.assertFalse(judge_stability_samples(self.samples(), protocol['automatic_search']['target_stability']))

    def test_toppling_and_falling_remain_unstable(self):
        limits = default_protocol()['initial_hold_probe']
        for changes in (dict(rotation_rad=.23), dict(displacement_m=.03),
                        dict(displacement_m=.002), dict(rotation_rad=.03)):
            with self.subTest(changes=changes):
                self.assertFalse(judge_stability_samples(self.samples(**changes), limits))

    def test_excursion_cannot_hide_behind_a_quiet_final_frame(self):
        rows = self.samples()
        rows[0]['displacement_m'] = .04
        rows[-1].update(linear_speed_m_s=0., angular_speed_rad_s=0.)
        self.assertFalse(judge_stability_samples(rows, default_protocol()['initial_hold_probe']))

    def test_nonfinite_velocity_is_not_jitter(self):
        with self.assertRaises(ValueError):
            judge_stability_samples(self.samples(linear_speed_m_s=float('nan')),
                                    default_protocol()['initial_hold_probe'])
