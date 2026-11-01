import copy
import importlib.util
from pathlib import Path
from unittest.mock import patch
import unittest
import test_actor as fixtures
FakeBackend = fixtures.FakeBackend
from actor.runner import Runner
from actor.storage import read, write, digest

spec = importlib.util.spec_from_file_location('engineering_guard', Path(__file__).resolve().parents[1] / 'engineering/v0.2/lift_guard.py')
guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)


class GuardTests(unittest.TestCase):
    def sample(self, z=.03, hand=.07, scene=1, time=1):
        return dict(points=[[0, 0, z]] * 200, hand=[0, 0, hand], scene=scene,
                    timestamp=time, target='bowl', camera='agentview', frame='robot_base',
                    camera_pose=[0, 0, 0, 1, 0, 0, 0], identity_ok=True, quality_ok=True, filtered=False)

    def test_lift_and_empty_grasp(self):
        a = self.sample(); b = self.sample(.17, .21, time=2)
        self.assertEqual(guard.lift_guard(a, b)['assessment'], 'supported')
        b['points'] = a['points']
        self.assertEqual(guard.lift_guard(a, b)['assessment'], 'not_supported')

    def test_old_self_proof_and_background_outliers(self):
        a = self.sample(); b = self.sample(hand=.21, time=2)
        b['points'] += [[0, 0, .18]] * 101
        cropped = [p for p in b['points'] if p[2] >= .1528]
        self.assertGreater(min(p[2] for p in cropped), .10)  # Old false positive.
        self.assertEqual(guard.lift_guard(a, b)['assessment'], 'not_supported')
        b['filtered'] = True
        self.assertEqual(guard.lift_guard(a, b)['assessment'], 'unknown')

    def test_missing_empty_old_scene_and_ambiguous_identity(self):
        a = self.sample(); b = self.sample(.17, .21, time=2)
        for changed in [None, {**b, 'points': []}, {**b, 'scene': 2}, {**b, 'identity_ok': False},
                        {**b, 'timestamp': 1}, {**b, 'quality_ok': False}]:
            self.assertEqual(guard.lift_guard(a, changed)['assessment'], 'unknown')


class V2Tests(unittest.TestCase):
    setUp = fixtures.ActorTests.setUp
    tearDown = fixtures.ActorTests.tearDown
    request = fixtures.ActorTests.request
    feedback = fixtures.ActorTests.feedback

    def entry(self, **kw):
        return dict(id='rotation', kind='hypothesis', scope='conditional', claim='The intended rotation may be reachable.',
                    conditions='Same arm geometry', assessment='untested', reason='Not attempted yet', evidence_refs=[], **kw)

    def add_entry(self):
        self.runner.handle({'op': 'learn', 'knowledge': [self.entry()]})

    def test_link_requires_review_even_if_program_returns(self):
        self.add_entry()
        self.runner.handle(self.request(knowledge_refs=['rotation']))
        k = self.runner.state['learning']['knowledge'][0]
        self.assertTrue(k['trials'][0]['program_ok'])
        self.assertEqual(k['assessment'], 'untested')
        before = copy.deepcopy(self.runner.state)
        journal = (self.root / 'events.jsonl').read_bytes()
        with self.assertRaises(ValueError): self.feedback('a')
        self.assertEqual(before, self.runner.state)
        self.assertEqual(journal, (self.root / 'events.jsonl').read_bytes())
        item = {**self.entry(), 'assessment': 'inconclusive', 'reason': 'Return did not establish intended stage', 'evidence_refs': ['receipts/a.json']}
        self.feedback('a', knowledge=[item])
        self.assertFalse(self.runner.pending_reviews())
        self.runner.handle(self.request('b'))
        k = self.runner.state['learning']['knowledge'][0]
        self.assertEqual(k['assessment'], 'inconclusive')
        self.assertEqual(k['validity'], 'needs_revalidation')
        self.assertEqual(len(k['trials']), 1)

    def test_failed_update_has_no_partial_write(self):
        self.add_entry()
        state = copy.deepcopy(self.runner.state)
        paths = ['state.json', 'events.jsonl', 'workspace/learning_state.json']
        data = {p: (self.root / p).read_bytes() for p in paths}
        with self.assertRaises(ValueError):
            self.runner.handle({'op': 'learn', 'plan': 'Would be changed', 'knowledge': [self.entry(), {'id': 'bad', 'kind': 'invalid'}]})
        self.assertEqual(state, self.runner.state)
        self.assertEqual(data, {p: (self.root / p).read_bytes() for p in paths})

    def test_contradiction_supersession_and_submission_review(self):
        self.add_entry(); self.runner.handle(self.request(knowledge_refs=['rotation'], program='code/fail.py'))
        item = {**self.entry(), 'assessment': 'contradicted', 'reason': 'Fixture contradicted this hypothesis', 'evidence_refs': ['receipts/a.json']}
        self.feedback('a', knowledge=[item])
        with self.assertRaises(ValueError): self.runner.handle({'op': 'submit', 'program': 'code/good.py', 'reason': 'fixture'})
        self.runner.handle({'op': 'learn', 'knowledge': [{**item, 'assessment': 'superseded', 'reason': 'No longer active'}]})
        k = self.runner.state['learning']['knowledge'][0]
        self.assertEqual([x['assessment'] for x in k['assessment_history']], ['untested', 'contradicted', 'superseded'])
        self.runner.handle({'op': 'submit', 'program': 'code/good.py', 'reason': 'fixture', 'knowledge_review': []})

    def test_analysis_receipt_script_snapshot_and_reference(self):
        p = self.root / 'workspace/analysis/a.py'; p.write_text("print('analysis')")
        with patch('actor.sandbox.analyze', return_value={'returncode': 0, 'stdout': 'analysis', 'stderr': ''}):
            r = self.runner.handle({'op': 'analyze', 'id': 'analysis01', 'script': 'analysis/a.py'})
        p.write_text('changed')
        self.assertEqual((self.root / 'workspace' / r['script_snapshot']).read_text(), "print('analysis')")
        self.runner.handle({'op': 'learn', 'knowledge': [{**self.entry(), 'assessment': 'inconclusive', 'reason': 'Offline only', 'evidence_refs': ['receipts/analysis01.json']}]})
        self.runner.verify()
        self.assertEqual(self.runner.budget.state['ticks'], 0)

    def test_recover_completed_receipt_before_state_save(self):
        self.add_entry()
        before = read(self.root / 'state.json')
        self.runner.handle(self.request(knowledge_refs=['rotation']))
        write(self.root / 'state.json', before)  # Simulate interruption after receipt commit.
        restored = Runner(self.root, FakeBackend)
        self.assertEqual(restored.state['pending_feedback'], 'a')
        self.assertEqual(restored.pending_reviews(), {'rotation': 'a'})

    def test_snapshot_and_version(self):
        m = read(self.root / 'manifest.json')
        self.assertEqual(m['actor_version'], '0.2.0'); self.assertEqual(m['schema_version'], 2)
        for name, sha in m['snapshots'].items():
            self.assertEqual(digest((self.root / name).read_bytes()), sha)

    def test_interrupted_link_review_and_learning_commit_recovery(self):
        self.add_entry()
        request = self.request('interrupted', knowledge_refs=['rotation'])
        from actor.storage import immutable
        immutable(self.root / 'attempts/interrupted/request.json', request)
        self.runner.budget.begin('interrupted', billing='normal', phase='learning', max_ticks=3, new_episode=True)
        self.runner.budget.before_tick()
        restored = Runner(self.root, FakeBackend)
        self.assertEqual(restored.pending_reviews(), {'rotation': 'interrupted'})
        self.assertEqual(restored.state['learning']['knowledge'][0]['trials'][0]['status'], 'interrupted')
        before = read(self.root / 'state.json')
        restored.handle({'op':'learn','after':'interrupted','observed':'Interrupted before a completed stage',
            'next':'Reconfirm state after reset','knowledge':[{**self.entry(),'assessment':'inconclusive',
            'reason':'No completed trial','evidence_refs':['receipts/interrupted.json']}]})
        write(self.root / 'state.json', before)  # Journal commit exists; materialized state lost.
        resumed = Runner(self.root, FakeBackend)
        self.assertIsNone(resumed.state['pending_feedback'])
        self.assertEqual(resumed.state['learning']['knowledge'][0]['assessment'], 'inconclusive')

    def test_explicitly_reviewed_unknown_may_be_submitted(self):
        self.add_entry()
        self.runner.handle({'op':'submit','program':'code/good.py','reason':'Unresolved hypothesis is not a dependency',
                            'knowledge_review':['rotation']})
        self.assertEqual(self.runner.state['status'], 'submitted')
