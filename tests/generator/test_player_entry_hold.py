import copy
import unittest
from tests.integration.audit_lift_player_entry import validate_entry_rows


class PlayerEntryHoldTests(unittest.TestCase):
    def rows(self):
        return [dict(phase='player_entry_reset' if i==0 else 'initial_hold',time=.5+i*.05,qpos=[0.,1.],action=None if i==0 else [0.]*7) for i in range(21)]

    def test_exact_original_control_period_and_one_second_are_required(self):
        self.assertTrue(validate_entry_rows(self.rows(),20.,1.))
        for fault in ('short','phase','order','duration','action','nonfinite','dimensions'):
            with self.subTest(fault=fault):
                rows=self.rows()
                if fault=='short':rows.pop()
                if fault=='phase':rows[-1]['phase']='grasp_hold'
                if fault=='order':rows[8]['time']=rows[7]['time']
                if fault=='duration':rows[-1]['time']+=.001
                if fault=='action':rows[5]['action'][-1]=1.
                if fault=='nonfinite':rows[3]['qpos'][0]=float('nan')
                if fault=='dimensions':rows[3]['qpos'].append(0.)
                with self.assertRaises(ValueError):validate_entry_rows(rows,20.,1.)

    def test_native_joint_controller_action_dimension_is_explicit(self):
        rows=self.rows()
        for row in rows[1:]:row['action']=[0.]*8
        self.assertTrue(validate_entry_rows(rows,20.,1.,action_dim=8))
        with self.assertRaises(ValueError):validate_entry_rows(rows,20.,1.,action_dim=7)
        with self.assertRaises(ValueError):validate_entry_rows(rows,20.,1.,action_dim=0)


if __name__=='__main__':unittest.main()
