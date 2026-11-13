import unittest
from task_generator.catalog import canonical_reference

class CatalogTest(unittest.TestCase):
    def test_dataset_aliases_share_structure(self):
        self.assertEqual(canonical_reference('robosuite','NutAssemblySquare')['structure_id'],
                         canonical_reference('robomimic','Square')['structure_id'])
        self.assertEqual(canonical_reference('robosuite','Lift')['structure_id'],
                         canonical_reference('robomimic','Lift')['structure_id'])
        self.assertEqual(canonical_reference('robomimic','can')['structure_id'],
                         canonical_reference('robosuite','PickPlaceCan')['structure_id'])
        with self.assertRaises(ValueError):canonical_reference('robomimic','Stack')

    def test_real_variants_and_complete_structures_are_preserved(self):
        d0=canonical_reference('mimicgen','Square_D0')
        d1=canonical_reference('mimicgen','Square_D1')
        self.assertEqual(d0['structure_id'],d1['structure_id'])
        self.assertNotEqual(d0['variant'],d1['variant'])
        for a,b in [('Stack','StackThree'),('Coffee','CoffeePreparation')]:
            self.assertNotEqual(canonical_reference('mimicgen',a)['structure_id'],
                                canonical_reference('mimicgen',b)['structure_id'])
        self.assertNotEqual(canonical_reference('mimicgen','Kitchen')['structure_id'],
                            canonical_reference('d4rl','kitchen-complete-v0')['structure_id'])

    def test_latched_door_is_not_plain_hinge(self):
        self.assertEqual(canonical_reference('robosuite','Door')['family'],'Mix')
        self.assertEqual(canonical_reference('robosuite','Door',use_latch=False)['family'],'F10')

    def test_excluded_embodiments_are_not_reference_tasks(self):
        for task in ('TwoArmLift','Wipe'):
            with self.assertRaises(ValueError):canonical_reference('robosuite',task)
        with self.assertRaises(ValueError):canonical_reference('robosuite','Lift',robot='Sawyer')
        with self.assertRaises(ValueError):canonical_reference('robosuite','Lift',gripper='WipingGripper')
