import json
import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import requests
from experiment_player.server import Server, handler
from experiment_player.core import Console
from robol2l_deploy.platforms.franka.panel_presence import PanelPresence
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.web import hardware_handler
from robol2l_deploy.cap.agent_tools import CodingWorkspace
from robol2l_deploy.cap.experiment import ExperimentController


class PresenceTests(unittest.TestCase):
    def test_expiration_crash_and_late_heartbeat(self):
        clock=Mock(return_value=0)
        p=PanelPresence(clock=clock,ttl=5)
        a,b=[p.update('open')['page'] for _ in range(2)]
        clock.return_value=4
        p.update('pulse',b)
        clock.return_value=5
        self.assertFalse(p.contains(a))
        self.assertTrue(p.contains(b))
        with self.assertRaisesRegex(ValueError,'expired'): p.update('pulse',a)
        clock.return_value=9
        self.assertFalse(p.present())
        with self.assertRaisesRegex(ValueError,'release_pending'): p.update('open')
        p.cleaned()
        self.assertNotEqual(p.update('open')['page'],a)

    def test_reload_rotates_lease_and_ticket_in_either_arrival_order(self):
        for detach_first in (True, False):
            with self.subTest(detach_first=detach_first):
                clock = Mock(return_value=0)
                p = PanelPresence(clock=clock)
                old = p.update('attach')
                if detach_first:
                    p.update('close', old['page'])
                    self.assertFalse(p.present())
                    self.assertFalse(p.cleanup_pending)
                    self.assertFalse(p.contains(old['handoff']))
                    with self.assertRaisesRegex(ValueError, 'expired'):
                        p.update('pulse', old['page'])
                    with self.assertRaisesRegex(ValueError, 'release_pending'):
                        p.update('attach')
                clock.return_value = 7
                new = p.update('resume', old['handoff'])
                self.assertNotEqual(old['handoff'], new['handoff'])
                p.update('close', old['page'])
                clock.return_value = 10
                self.assertTrue(p.contains(new['page']))
                self.assertFalse(p.contains(old['page']))
                self.assertFalse(p.cleanup_pending)
                with self.assertRaisesRegex(ValueError, 'expired'):
                    p.update('resume', old['handoff'])

    def test_abandoned_handoff_expires_once_and_cannot_cross_cleanup_or_restart(self):
        clock = Mock(return_value=0)
        p = PanelPresence(clock=clock)
        a, b = p.update('attach'), p.update('attach')
        p.update('close', a['page'])
        clock.return_value = 9
        self.assertTrue(p.contains(b['page']))
        self.assertFalse(p.cleanup_pending)
        p.update('close', b['page'])
        clock.return_value = 16
        p.update('close', b['page'])  # A late stream close cannot extend the window.
        clock.return_value = 17
        with self.assertRaisesRegex(ValueError, 'release_pending'):
            p.update('resume', b['handoff'])
        self.assertTrue(p.cleanup_pending)
        p.cleaned()
        for station in (p, PanelPresence()):
            for old in (a, b):
                with self.assertRaisesRegex(ValueError, 'expired'):
                    station.update('resume', old['handoff'])

    def test_stream_loss_revokes_key_but_same_document_can_return_after_reload_window(self):
        clock = Mock(return_value=0)
        p = PanelPresence(clock=clock)
        old=p.update('attach')
        clock.return_value=14
        p.update('pulse',old['page'])
        clock.return_value=16
        p.disconnected(old['page'])
        clock.return_value=85
        self.assertFalse(p.contains(old['page']))
        with self.assertRaisesRegex(ValueError,'release_pending'): p.update('attach')
        new=p.update('resume',old['handoff'])
        p.disconnected(old['page'])
        p.update('close',old['page'])
        self.assertTrue(p.contains(new['page']))
        self.assertFalse(p.cleanup_pending)

    def test_stream_loss_and_pagehide_use_earliest_applicable_deadline(self):
        for explicit,clock_end,reason in [(True,12,'page_closed'),(False,75,'stream_lost')]:
            with self.subTest(explicit=explicit):
                clock=Mock(return_value=0)
                p=PanelPresence(clock=clock)
                old=p.update('attach')
                clock.return_value=2
                p.disconnected(old['page'])
                if explicit:
                    clock.return_value=4
                    p.update('close',old['page'])
                    clock.return_value=7
                    p.update('close',old['page'])
                clock.return_value=clock_end-.01
                self.assertFalse(p.present())
                self.assertFalse(p.cleanup_pending)
                clock.return_value=clock_end
                with self.assertRaisesRegex(ValueError,'release_pending'): p.update('resume',old['handoff'])
                self.assertEqual(p.cleanup_reason, reason)

    def test_refresh_keeps_running_runtime_and_true_close_cleans_up(self):
        clock = Mock(return_value=0)
        presence = PanelPresence(clock=clock)
        with tempfile.TemporaryDirectory() as tmp:
            adapter = MockAdapter()
            adapter._desk_control = Mock()
            adapter.desk_operation('execution')
            adapter.release_desk_control = Mock(wraps=adapter.release_desk_control)
            rt = StationRuntime(adapter, Path(tmp)/'rt')
            console = Console(Path(tmp)/'console')
            experiment = ExperimentController(rt, lambda: None, Path(tmp)/'experiments')
            experiment.busy = Mock(return_value=True)
            with patch('robol2l_deploy.platforms.franka.panel_presence.PanelPresence', return_value=presence), \
                 patch('robol2l_deploy.cap.experiment.ExperimentController', return_value=experiment):
                srv = Server(('127.0.0.1',0), hardware_handler(handler(console),rt))
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            url = f'http://127.0.0.1:{srv.server_port}/api/hardware/'
            client = requests.Session()
            client.trust_env = False
            session = client.get(url+'session')
            self.assertTrue(session.json()['page_handoff'])
            headers = {'X-Console-Request':'1','X-Runtime-Id':session.headers['X-Runtime-Id']}
            def post(route,data,page=None):
                return client.post(url+route,json=data,headers={**headers,**({'X-Control-Page':page} if page else {})},timeout=2)
            try:
                rt.allow_motion = True
                interrupted = post('page/attach',{}).json()
                live = client.get(url+'page/live',headers={**headers,'X-Control-Page':interrupted['page']},stream=True,timeout=3)
                live.raise_for_status()
                live.close()
                for _ in range(60):
                    if not presence.contains(interrupted['page']): break
                    time.sleep(.05)
                self.assertFalse(presence.contains(interrupted['page']))
                clock.return_value = 25
                time.sleep(.65)
                old = post('page/resume',{'handoff':interrupted['handoff']}).json()
                self.assertFalse(rt.paused)
                self.assertFalse(experiment.stop.is_set())
                adapter.release_desk_control.assert_not_called()
                post('page/close',{'page':old['page']}).raise_for_status()
                time.sleep(.65)  # Let the actual watchdog run between the two documents.
                self.assertFalse(rt.paused)
                self.assertFalse(experiment.stop.is_set())
                self.assertTrue(rt.allow_motion)
                adapter.release_desk_control.assert_not_called()
                new = post('page/resume',{'handoff':old['handoff']}).json()
                post('page/close',{'page':old['page']}).raise_for_status()
                self.assertEqual(post('desk-operation',{'action':'acquire','confirmed':True},old['page']).status_code,409)
                for invalid in (None,old['page']):
                    reply=post('desk-control/release',{},invalid)
                    self.assertEqual((reply.status_code,reply.json()['error']),(409,'live_control_page_required'))
                for route,body in [('desk-operation',{'confirmed':True,'action':action}) for action in
                        ('programming','execution','enable_fci','acquire')]+[('desk-control/release',{})]:
                    response=post(route,body,new['page'])
                    self.assertEqual(response.status_code,409)
                    self.assertEqual(response.json()['error'],'experiment_busy')
                self.assertEqual((adapter.desk_mode,adapter.desk_fci,adapter.desk_has_control),('Execution','Active',True))
                adapter.release_desk_control.assert_not_called()
                self.assertEqual(post('page/pulse',{'page':new['page']}).status_code,200)
                post('page/close',{'page':new['page']}).raise_for_status()
                clock.return_value = 33
                for _ in range(30):
                    if adapter.release_desk_control.called: break
                    time.sleep(.05)
                self.assertTrue(rt.paused)
                self.assertTrue(experiment.stop.is_set())
                adapter.release_desk_control.assert_called_once()
                self.assertFalse(adapter.desk_has_control)
                self.assertEqual(post('page/resume',{'handoff':new['handoff']}).status_code,409)
                self.assertFalse(adapter.executions)
            finally:
                client.close();srv.shutdown();srv.server_close();rt.close();console.shutdown()

    def test_closing_requesting_tab_during_grant_does_not_borrow_second_tab(self):
        from concurrent.futures import ThreadPoolExecutor
        from robol2l_deploy.platforms.franka.adapters.desk import DeskControl
        grant,done=threading.Event(),threading.Event()
        device=Mock(has_control=False)
        device.operating_mode.value='Execution'
        def wait_for_grant(**_):
            grant.set()
            if not done.wait(5): raise RuntimeError('fixture grant timeout')
            device.has_control=True
        device.take_control.side_effect=wait_for_grant
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ',{'FRANKA_DESK_USERNAME':'fixture','FRANKA_DESK_PASSWORD':'fixture'}):
            adapter=MockAdapter()
            owner=adapter._desk_control=DeskControl('unused.invalid')
            owner.connection=Mock(return_value=device)
            owner.status=Mock(return_value={'recovery':None,'operating_mode':'Execution','brake_state':'Unlocked','fci':'Inactive'})
            adapter.desk_operation=owner.operate
            rt=StationRuntime(adapter,Path(tmp)/'rt')
            console=Console(Path(tmp)/'console')
            srv=Server(('127.0.0.1',0),hardware_handler(handler(console),rt))
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            url=f'http://127.0.0.1:{srv.server_port}/api/hardware/'
            headers={'X-Console-Request':'1','X-Runtime-Id':requests.get(url+'session',timeout=3).headers['X-Runtime-Id']}
            def post(route,data,page=None):
                return requests.post(url+route,json=data,headers={**headers,**({'X-Control-Page':page} if page else {})},timeout=6)
            try:
                other=post('page/attach',{}).json()['page']
                for action in ('programming','enable_fci'):
                    grant.clear();done.clear();device.has_control=False
                    page=post('page/attach',{}).json()['page']
                    with ThreadPoolExecutor(1) as workers:
                        future=workers.submit(post,'desk-operation',{'action':action,'confirmed':True},page)
                        try:
                            self.assertTrue(grant.wait(3))
                            post('page/close',{'page':page}).raise_for_status()
                            post('page/pulse',{'page':other}).raise_for_status()
                        finally:done.set()
                        receipt=future.result().json()
                    self.assertFalse(receipt['ok'])
                    self.assertFalse(receipt['command_sent'])
                    self.assertEqual(receipt['error'],'live_control_page_required')
                device.enable_fci.assert_not_called()
                device.set_mode_programming.assert_not_called()
                self.assertEqual(adapter.executions,0)
            finally:
                done.set();srv.shutdown();srv.server_close();rt.close();console.shutdown()

    def test_last_page_releases_once_no_motion_and_blocks_stale_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            adapter=MockAdapter()
            desk=adapter._desk_control=Mock()
            adapter.release_desk_control=Mock(side_effect=[{'ok':False,'control_release_confirmed':False},
                {'ok':True,'control_release_confirmed':True}])
            runtime=StationRuntime(adapter,Path(tmp)/'runtime')
            console=Console(Path(tmp)/'console')
            srv=Server(('127.0.0.1',0),hardware_handler(handler(console),runtime))
            threading.Thread(target=srv.serve_forever,daemon=True).start()
            url='http://127.0.0.1:%s/api/hardware/'%srv.server_port
            client=requests.Session();client.trust_env=False
            headers={'X-Console-Request':'1','X-Runtime-Id':client.get(url+'session').headers['X-Runtime-Id']}
            def post(route,data,extra=None):return client.post(url+route,json=data,headers={**headers,**(extra or {})},timeout=2)
            try:
                a,b=[post('page/open',{}).json()['page'] for _ in range(2)]
                post('page/close',{'page':a})
                self.assertTrue(desk.panel_present())
                self.assertEqual(post('desk-operation',{'action':'acquire','confirmed':True},{'X-Control-Page':a}).status_code,409)
                live=client.get(url+'page/live',headers={**headers,'X-Control-Page':b},stream=True,timeout=5)
                self.assertEqual(live.status_code,200)
                live.close()  # Abrupt disconnect, no pagehide or explicit close.
                for _ in range(25):
                    if not desk.panel_present():break
                    time.sleep(.02)
                self.assertFalse(desk.panel_present())
                self.assertEqual(post('page/open',{}).status_code,409)
                for _ in range(40):
                    if adapter.release_desk_control.call_count==2:break
                    time.sleep(.05)
                self.assertEqual(adapter.release_desk_control.call_count,2)
                self.assertEqual(post('page/pulse',{'page':b}).status_code,409)
                self.assertTrue(post('page/open',{}).ok)
                self.assertFalse(adapter.executions)
            finally:
                client.close();srv.shutdown();srv.server_close();runtime.close();console.shutdown()

    def test_tool_activity_exists_before_tool_returns_and_has_no_arguments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'manifest.json').write_text(json.dumps(dict(images=[],text_files=['input.md'])))
            ws=CodingWorkspace(root)
            def inspect(*_):
                event=json.loads((root/'activity.jsonl').read_text())
                self.assertEqual(set(event),{'tool','time'})
                self.assertEqual(event['tool'],'list_files')
            ws._call=inspect
            ws.call('list_files',{})
            controller=ExperimentController.__new__(ExperimentController)
            controller.stop=threading.Event()
            controller.state={'session_id':'new','status':'generating'}
            controller._agent_activity={'session_id':'old','tool':'write_file'}
            self.assertEqual(controller.current_agent_activity(),{})
            controller._agent_activity['session_id']='new'
            self.assertEqual(controller.current_agent_activity()['tool'],'write_file')
            controller.stop.set()
            self.assertEqual(controller.current_agent_activity(),{})
