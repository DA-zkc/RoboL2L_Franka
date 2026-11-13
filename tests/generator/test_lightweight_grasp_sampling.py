import copy
import math
import unittest

class LightweightSamplingTests(unittest.TestCase):
    def test_reallocation_keeps_count_and_adds_edge_tilt_without_moving_asset(self):
        from task_generator.native_grasp_sampling import box_surface_samples
        from task_generator.native_candidates import box_pose_candidates
        box=dict(center_m=[.1,.2,.3],half_size_m=[.04,.02,.01],rotation=[[1,0,0],[0,1,0],[0,0,1]],native_geom='shape')
        geometry=dict(max_jaw_width_m=.09,pad_offset_eef_m=[0,0,.01],eef_from_contact=[[1,0,0],[0,1,0],[0,0,1]],approach_distance_m=.08)
        before=copy.deepcopy((box,geometry));base=box_pose_candidates(box,**geometry)
        rows=box_surface_samples(box,geometry)
        self.assertEqual(len(rows),len(base)*8)
        self.assertEqual((box,geometry),before)
        self.assertEqual(len(set(r['candidate_id'] for r in rows)),len(rows))
        edges=[r for r in rows if r['native_geometry_sampling']['kind']=='box_edge_tilt']
        self.assertTrue(edges)
        for r in rows:
            R=r['pose']['rotation'];p=r['pose']['position_m']
            center=[p[i]+sum(R[i][j]*geometry['pad_offset_eef_m'][j] for j in range(3)) for i in range(3)]
            self.assertTrue(all(abs(center[i]-box['center_m'][i])<=box['half_size_m'][i]+1e-12 for i in range(3)))
            self.assertAlmostEqual(math.dist(p,r['approach_pose']['position_m']),.08)
            for a in range(3):
                for b in range(3):self.assertAlmostEqual(sum(R[i][a]*R[i][b] for i in range(3)),float(a==b))
        self.assertTrue(any(max(abs(v) for v in r['pose']['rotation'][2])<.999 for r in edges))

    def test_shifted_rotated_geometry_changes_samples_equivariantly(self):
        from task_generator.native_grasp_sampling import box_surface_samples
        box=dict(center_m=[0,0,0],half_size_m=[.04,.02,.01],rotation=[[1,0,0],[0,1,0],[0,0,1]],native_geom='shape')
        g=dict(max_jaw_width_m=.09,pad_offset_eef_m=[0,0,0],eef_from_contact=[[1,0,0],[0,1,0],[0,0,1]],approach_distance_m=.08)
        first=box_surface_samples(box,g)
        second=box_surface_samples(dict(box,center_m=[1,2,3],rotation=[[0,-1,0],[1,0,0],[0,0,1]]),g)
        for a,b in zip(first,second):
            x,y,z=a['pose']['position_m']
            for got,want in zip(b['pose']['position_m'],[1-y,2+x,3+z]):self.assertAlmostEqual(got,want)
