import json
import tempfile
import time
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock
import requests
from franka_player.server import Server, handler
from franka_player.core import Console
from robol2l_deploy.panel_presence import PanelPresence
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
