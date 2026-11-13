"""Actual reduced source measurements exercise pure mapper guards, no scene."""
import copy
import importlib.util
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).parents[1]/'fixtures/lift_native_bad_controls/source-cube-reduced.json'


def fixture():
    source=json.loads(ROOT.read_text());caps=source['dynamic']['metadata']['applied_physics_profile']
    keys=('profile_ref','max_penetration_m','max_revolute_violation_rad','max_prismatic_violation_m','workspace_bounds_m','allowed_contact_depth_m')
    evaluation={key:copy.deepcopy(caps[key]) for key in keys};return source,evaluation


class NativeBadControlContentTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('task_generator.lift_native_bad_controls'),'source physics/search mapper absent')
        from task_generator import lift_native_bad_controls
        return lift_native_bad_controls

    def test_actual_six_physics_patches_are_rejudged_from_measurements(self):
        m=self.module();s,e=fixture();rows=m.physics_fault_outcomes(s['sidecar'],e,joint_names=s['joint_names'],cap_profile=s['dynamic']['metadata']['applied_physics_profile'])
        self.assertEqual(len(rows),6);self.assertTrue(all(row['status']=='fail' for row in rows))
        loose=copy.deepcopy(e);loose['allowed_contact_depth_m']['7:83']=.1
        rows=m.physics_fault_outcomes(s['sidecar'],loose,joint_names=s['joint_names'],cap_profile=s['dynamic']['metadata']['applied_physics_profile'])
        self.assertEqual(next(row for row in rows if row['check_id']=='penetration')['status'],'pass')

    def test_fault_kind_patch_address_geometry_and_raw_stats_cannot_be_replaced(self):
        m=self.module()
        for mutation in ('id','duplicate','missing','dof','mass_group','joint_name','collision','penetration_pair','outside','raw'):
            with self.subTest(mutation=mutation):
                s,e=fixture();r=s['sidecar']['physics_fault_controls']
                if mutation=='id':r[0]['check_id']='target_workspace'
                if mutation=='duplicate':r[-1]=copy.deepcopy(r[0])
                if mutation=='missing':r.pop()
                if mutation=='dof':r[0]['injection']['index']=0
                if mutation=='mass_group':r[1]['injection']['weld_body_ids']=[0]
                if mutation=='joint_name':r[2]['injection']['joint_name']='invented'
                if mutation=='collision':r[3]['injection']['geom_ids']=[7]
                if mutation=='penetration_pair':r[4]['measurements']['contacts'][0]['geom_pair']=[1,2]
                if mutation=='outside':r[5]['measurements']['target_positions_m'][0][0]=0.
                if mutation=='raw':r[0]['measurements']['finite']=True
                with self.assertRaises(ValueError):m.physics_fault_outcomes(s['sidecar'],e,joint_names=s['joint_names'],cap_profile=s['dynamic']['metadata']['applied_physics_profile'])

    def test_actual_search_misses_stay_unknown_without_qualifying_old_positive_guards(self):
        m=self.module();s,e=fixture();rows=m.search_control_outcomes(s['search'],s['sidecar'],s['dynamic'],joint_names=s['joint_names'])
        self.assertEqual({r['kind'] for r in rows},{'ik_search_miss','path_search_miss','missing_true_pad_contact'})
        self.assertTrue(all(r['status']=='unknown' and not r['facts']['positive_qualification'] for r in rows))
        for change in ('impossible','budget','target','path','pads','comparison','pose'):
            s,e=fixture();q=s['search']
            if change=='impossible':q['bad_cases'][0]['observed']['status']='fail'
            if change=='budget':q['bad_cases'][0]['observed']['attempts_used']=0
            if change=='target':q['bad_cases'][0]['target_position_m']=[0,0,0]
            if change=='path':q['bad_cases'][1]['target_qpos'][1]+=.1
            if change=='pads':q['bad_cases'][2]['observed']['reason']='collision_free_attached_lift'
            if change=='comparison':q['model_comparison']['checks'].pop()
            if change=='pose':q['key_pose_positive_controls'][0]['result']['position_error_m']=1.
            with self.assertRaises(ValueError):m.search_control_outcomes(q,s['sidecar'],s['dynamic'],joint_names=s['joint_names'])

    def test_every_bad_report_keeps_all_other_required_ids_unknown(self):
        m=self.module()
        for cid,status in [('penetration','fail'),('oracle.key_poses','unknown')]:
            report=m.control_report('task','a'*64,'verify:F01_v1',1001,cid,status,['actual-raw-ref'],[],'typed control only')
            self.assertEqual(next(c for c in report['checks'] if c['check_id']==cid)['status'],status)
            self.assertTrue(all(c['status']=='unknown' for c in report['checks'] if c['check_id']!=cid))


if __name__=='__main__':unittest.main()
