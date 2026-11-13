"""Finite shared path search preserves checked edges and unknown outcomes."""
import math
import unittest


class PathSearchTests(unittest.TestCase):
    def search(self, start, goal, edge, limits=None):
        from task_generator.path_search import search_checked_path
        return search_checked_path(start, goal, limits or [(-1.,1.)]*len(start),
            edge, attempts=800, step=.1, seed=9, heartbeat=lambda:None)

    @staticmethod
    def edge(a,b):
        # A genuine segment/sphere collision test, including both endpoints.
        v=[y-x for x,y in zip(a,b)];c=[.25,0.]
        den=sum(x*x for x in v)
        t=max(0.,min(1.,sum((y-x)*z for x,y,z in zip(a,c,v))/den)) if den else 0.
        distance=math.dist([x+t*y for x,y in zip(a,v)],c)
        return dict(status='pass' if distance>.06 else 'unknown',qpos=list(b),
                    samples_checked=2,reason='checked_test_geometry')

    def test_blocked_straight_line_can_find_checked_detour(self):
        self.assertEqual(self.edge([0.,0.],[.5,0.])['status'],'unknown')
        r=self.search([0.,0.],[.5,0.],self.edge)
        self.assertEqual(r['status'],'pass')
        self.assertGreater(len(r['waypoints']),2)
        self.assertEqual(r['waypoints'][0],[0.,0.]);self.assertEqual(r['waypoints'][-1],[.5,0.])
        for a,b in zip(r['waypoints'],r['waypoints'][1:]):self.assertEqual(self.edge(a,b)['status'],'pass')
        self.assertEqual(r,self.search([0.,0.],[.5,0.],self.edge))

    def test_blocked_endpoint_stays_unknown(self):
        self.assertEqual(self.search([0.,0.],[.25,0.],self.edge)['status'],'unknown')

    def test_no_detour_in_one_dimension_does_not_claim_impossibility_or_pass(self):
        def edge(a,b):return dict(status='unknown' if min(a[0],b[0])<=.25<=max(a[0],b[0]) else 'pass',qpos=b,samples_checked=2)
        r=self.search([0.],[.5],edge)
        self.assertEqual(r['status'],'unknown');self.assertEqual(r['reason'],'finite_checked_path_search_exhausted')

    def test_clear_path_retains_exact_endpoints_and_evidence(self):
        r=self.search([0.,.5],[.5,.5],self.edge)
        self.assertEqual(r['status'],'pass');self.assertEqual(len(r['segments']),1)
        self.assertEqual(r['segments'][0]['reason'],'checked_test_geometry')

    def test_cancelled_lease_stops_before_any_native_edge(self):
        from task_generator.path_search import search_checked_path
        def heartbeat():raise RuntimeError('cancelled lease')
        def edge(a,b):self.fail('cancelled work must not start native checks')
        with self.assertRaisesRegex(RuntimeError,'cancelled lease'):
            search_checked_path([0.],[.5],[(-1.,1.)],edge,attempts=8,step=.1,seed=0,heartbeat=heartbeat)

