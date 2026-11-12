import unittest
from runtime_plugins.tg_generated_env.public_observation import compare_marker_images
class PublicObservationTests(unittest.TestCase):
    def test_visible_marker_must_affect_the_actual_ordinary_image(self):
        ordinary=[[[0,0,255],[10,10,10]],[[10,10,10],[10,10,10]]]
        hidden=[[[10,10,10],[10,10,10]],[[10,10,10],[10,10,10]]]
        result=compare_marker_images(ordinary,ordinary,hidden)
        self.assertTrue(result['visible']);self.assertEqual(result['changed_pixels'],1)
        self.assertTrue(compare_marker_images(list(reversed(ordinary)),ordinary,hidden)['visible'])
    def test_hidden_marker_or_a_different_camera_cannot_pass(self):
        ordinary=[[[0,0,255]]];different=[[[255,0,0]]]
        self.assertFalse(compare_marker_images(ordinary,ordinary,ordinary)['visible'])
        self.assertFalse(compare_marker_images(different,ordinary,different)['visible'])
