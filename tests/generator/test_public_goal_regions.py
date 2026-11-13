import unittest
import xml.etree.ElementTree as ET
from runtime_plugins.tg_generated_env.goal_regions import validate_public_goal_region,install_public_goal_regions
class PublicGoalRegionTests(unittest.TestCase):
    def profile(self):
        return dict(region_xy_lower_m=[-.09,.17],region_xy_upper_m=[-.01,.25],public_region=dict(schema_version='public_goal_region_v1',label='blue target region',color='blue',support_height_m=.9,source_region_name='main_table_stove_front_region',source_refs=['source:original-bddl'],source_xy_lower_m=[-.09,.17],source_xy_upper_m=[-.01,.25],translation_m=[0,0,0]))
    def test_public_instruction_and_real_visible_noncontact_geometry(self):
        row=validate_public_goal_region('goal',self.profile(),'Push the object into the blue target region.')
        world=ET.Element('worldbody');install_public_goal_regions(world,[row]);geoms=world.findall('geom')
        self.assertEqual(len(geoms),4)
        self.assertTrue(all(g.get('contype')=='0' and g.get('conaffinity')=='0' and g.get('group')=='1' for g in geoms))
        self.assertTrue(all(float(g.get('rgba').split()[-1])>0 for g in geoms))
    def test_hidden_goal_and_changed_source_region_rejected(self):
        with self.assertRaises(ValueError):validate_public_goal_region('goal',self.profile(),'Push the object.')
        p=self.profile();p['region_xy_upper_m'][0]=.3
        with self.assertRaises(ValueError):validate_public_goal_region('goal',p,'blue target region')
