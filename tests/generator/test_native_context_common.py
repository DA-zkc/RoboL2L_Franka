import unittest
from types import SimpleNamespace

class NativeContextCommonTests(unittest.TestCase):
    def test_binding_inventory_keeps_background_and_fixed_mechanisms(self):
        from task_generator.native_context import bind_entities
        class Model:
            def body_name2id(self,name):return {'a_body':1,'fixture_body':2,'background_body':3}[name]
            def joint_name2id(self,name):return {'a_joint':0,'slide_joint':1}[name]
            def site_name2id(self,name):return 4
            def geom_name2id(self,name):return 5
        env=SimpleNamespace(sim=SimpleNamespace(model=Model()))
        rows=[{'entity':'a','body':'a_body','joints':['a_joint'],'sites':[],'geoms':[]}, {'entity':'fixture','body':'fixture_body','joints':['slide_joint'],'sites':['handle'],'geoms':[]}, {'entity':'background','body':'background_body','joints':[],'sites':[],'geoms':['bg']}]
        result=bind_entities(env,rows)
        self.assertEqual(set(result),{'a','fixture','background'})
        self.assertEqual(result['fixture']['joint_ids'],[1])
        self.assertEqual(result['background']['joint_ids'],[])

    def test_missing_native_binding_is_global_error(self):
        from task_generator.native_context import bind_entities
        with self.assertRaises(ValueError):bind_entities(None,[{'entity':'a'}])

    def test_semantic_parts_keep_source_kind_and_actual_native_identity(self):
        from task_generator.native_context import bind_semantic_parts
        env=SimpleNamespace(sim=SimpleNamespace(model=SimpleNamespace(geom_name2id=lambda n:7)))
        assets=[{'entity':'a','semantic_parts':[{'name':'grasp_surface','kind':'grasp_region','native_kind':'geom','native_ref':'{entity}_wall','affordances':['graspable'],'profile_ref':'source'}]}]
        parts=bind_semantic_parts(env,assets)
        self.assertEqual(parts['a']['grasp_surface']['native_id'],7)
        self.assertEqual(parts['a']['grasp_surface']['native_ref'],'a_wall')
        self.assertEqual(parts['a']['grasp_surface']['kind'],'grasp_region')

    def test_rgb_requires_nonempty_three_channels_finite_nonflat_pixels(self):
        from task_generator.native_context import valid_rgb_frames
        self.assertTrue(valid_rgb_frames({'camera_image':[[[0,1,2],[3,4,5]]]}))
        for frame in ([],[[[1,1,1]]],[[[1,2]]],[[[1,float('nan'),2]]]):
            self.assertFalse(valid_rgb_frames({'camera_image':frame}))
        self.assertFalse(valid_rgb_frames({}))
