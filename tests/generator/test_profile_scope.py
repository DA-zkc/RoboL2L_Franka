import unittest

class ProfileScopeTests(unittest.TestCase):
    def test_calibrated_domain_is_distinct_from_product_recommendation(self):
        from task_generator.calibration import profile_scope_match
        profile={'calibration_scope':{'asset_hashes':['a'],'controller_hash':'c','scale_intervals':{'a':[.8,1.2]}}}
        self.assertTrue(profile_scope_match(profile,{'asset_hashes':['a'],'controller_hash':'c','scales':{'a':1.1}}).applicable)
        result=profile_scope_match(profile,{'asset_hashes':['b'],'controller_hash':'c','scales':{'b':1.}})
        self.assertFalse(result.applicable);self.assertEqual(result.action,'awaiting_calibration')
        self.assertFalse(result.product_unsupported)

    def test_no_scope_is_not_automatically_universal(self):
        from task_generator.calibration import profile_scope_match
        self.assertFalse(profile_scope_match({},{}).applicable)

    def test_contacts_rebind_names_not_old_model_ids(self):
        from task_generator.calibration import bind_contact_allowances
        profile={'named_contact_allowances':[{'geoms':['a','b'],'max_depth_m':.001}]}
        self.assertEqual(bind_contact_allowances(profile,{'a':9,'b':2}),{'2:9':.001})
        with self.assertRaises(ValueError):bind_contact_allowances(profile,{'a':9})

    def test_same_assets_different_controller_or_scale_need_new_evidence(self):
        from task_generator.calibration import profile_scope_match
        profile={'calibration_scope':{'asset_hashes':['a'],'controller_hash':'c','scale_intervals':{'a':[.8,1.2]}}}
        for facts in ({'asset_hashes':['a'],'controller_hash':'d','scales':{'a':1.}}, {'asset_hashes':['a'],'controller_hash':'c','scales':{'a':1.5}}):
            self.assertFalse(profile_scope_match(profile,facts).applicable)

    def test_same_source_additional_instances_do_not_change_calibrated_scale_scope(self):
        from task_generator.calibration import profile_scope_match
        profile={'calibration_scope':{'asset_hashes':['source'],'controller_hash':'controller','scale_intervals':{'asset:source':[.8,1.2]}}}
        self.assertTrue(profile_scope_match(profile,{'asset_hashes':['source'],'controller_hash':'controller','scales':{'asset:source':[1.,1.1,1.]}}).applicable)
        self.assertFalse(profile_scope_match(profile,{'asset_hashes':['source'],'controller_hash':'controller','scales':{'asset:source':[1.,1.3]}}).applicable)

    def test_measured_source_subset_is_allowed_but_new_source_is_not(self):
        from task_generator.calibration import profile_scope_match
        profile={'calibration_scope':{'asset_hashes':['a','b'],'controller_hash':'c','scale_intervals':{'a':[1,1],'b':[1,1]}}}
        self.assertTrue(profile_scope_match(profile,{'asset_hashes':['a'],'controller_hash':'c','scales':{'a':[1]}}).applicable)
        self.assertFalse(profile_scope_match(profile,{'asset_hashes':['a','unknown'],'controller_hash':'c','scales':{'a':[1]}}).applicable)
