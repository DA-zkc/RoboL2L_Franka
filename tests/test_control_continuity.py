"""Deterministic lost replies and page event orderings, using a simulated clock only."""
import random
import unittest
from unittest.mock import Mock

from robol2l_deploy.platforms.franka.panel_presence import PanelPresence


class ControlContinuityTests(unittest.TestCase):
    def test_lost_registration_reply_returns_one_live_document(self):
        for action in ('attach', 'resume'):
            with self.subTest(action=action):
                clock=Mock(return_value=0)
                p=PanelPresence(clock=clock)
                previous=p.update('attach') if action=='resume' else {}
                key=previous.get('handoff')
                document='a'*32
                result=p.update(action,key,request_id=document)
                clock.return_value=1
                self.assertEqual(p.update(action,key,request_id=document),result)
                self.assertEqual(list(p.pages),[result['page']])
                if key:
                    self.assertFalse(p.contains(previous['page']))
                    with self.assertRaisesRegex(ValueError,'expired'):
                        p.update('resume',key,request_id='b'*32)
                clock.return_value=75
                # Re-reading a lost reply does not count as a heartbeat.
                self.assertFalse(p.present())
                self.assertTrue(p.cleanup_pending)
                with self.assertRaisesRegex(ValueError,'release_pending'):
                    p.update(action,key,request_id=document)

    def test_reordered_notifications_two_tabs_and_silent_last_close(self):
        for seed in range(100):
            with self.subTest(seed=seed):
                rng=random.Random(seed)
                clock=Mock(return_value=0)
                p=PanelPresence(clock=clock)
                tabs=[p.update('attach'),p.update('attach')]
                for step in range(16):
                    i=rng.randrange(2)
                    old=tabs[i]
                    notifications=[lambda:p.disconnected(old['page']), lambda:p.update('close',old['page']),
                                   lambda:tabs.__setitem__(i,p.update('resume',old['handoff']))]
                    rng.shuffle(notifications)
                    for notify in notifications:
                        clock.return_value+=rng.uniform(0,.5)
                        notify()
                    self.assertFalse(p.contains(old['page']))
                    for tab in tabs: p.update('pulse',tab['page'])
                    self.assertFalse(p.cleanup_pending)
                p.update('close',tabs[0]['page'])
                p.disconnected(tabs[1]['page'])
                with self.assertRaisesRegex(ValueError,'release_pending'):p.update('attach')
                clock.return_value+=75
                self.assertFalse(p.present())
                self.assertTrue(p.cleanup_pending)
                p.cleaned()
                for tab in tabs:
                    with self.assertRaisesRegex(ValueError,'expired'):p.update('resume',tab['handoff'])
