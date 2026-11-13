import unittest
from runtime_plugins.tg_generated_env.parts import target_state_name


class NativePartTargetTests(unittest.TestCase):
    def assets(self):
        return [dict(entity='stove',native_binding=dict(body='{entity}_root',sites=['{entity}_region']),native_parts=dict(surface=dict(kind='body',name='{entity}_root'),cook_region=dict(kind='site',name='{entity}_region')))]

    def test_missing_named_part_cannot_expand_to_entire_asset(self):
        for target in ('stove.cook_regoin','stove.other_region'):
            with self.subTest(target=target),self.assertRaisesRegex(ValueError,'native target part.*declared'):
                target_state_name(target,self.assets())

    def test_explicit_whole_body_surface_and_original_site_remain_bound(self):
        self.assertEqual(target_state_name('stove',self.assets()),'stove')
        self.assertEqual(target_state_name('stove.surface',self.assets()),'stove')
        self.assertEqual(target_state_name('stove.cook_region',self.assets()),'stove_region')

    def test_surface_alias_must_be_explicit_and_site_must_belong_to_actual_binding(self):
        assets=self.assets();assets[0]['native_parts'].pop('surface')
        with self.assertRaisesRegex(ValueError,'native target part.*declared'):target_state_name('stove.surface',assets)
        assets[0]['native_parts']['cook_region']['name']='{entity}_absent'
        with self.assertRaisesRegex(ValueError,'not in native binding'):target_state_name('stove.cook_region',assets)
