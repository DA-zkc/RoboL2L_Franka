"""Credentials flow tests: fake processes/robot, no physical or online requests."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from robol2l_deploy.launcher import HarnessLauncher, launcher_handler
from robol2l_deploy.platforms.franka.adapters.desk import validate_credentials

CREDS = {'username':'desk-test-user', 'password':' test-password-never-log '}

class LauncherCredentialTests(unittest.TestCase):
    def test_validation_preserves_password_and_rejects_bad_input(self):
        self.assertEqual(validate_credentials(CREDS), CREDS)
        for value in ({}, {'username':'u','password':''}, {'username':'u','password':'x\0y'},
                      {'username':'u','password':'p','extra':'x'}):
            with self.assertRaisesRegex(ValueError,'^desk_credentials_required$'):
                validate_credentials(value)

    def test_spawn_environment_only_and_mock_never_receives_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = HarnessLauncher(directory, 'config/reference/station.json', runtime_port=0)
            manager.probe = lambda: {'session_id':manager.record['session_id']} if manager.record.get('active') else None
            process = Mock(pid=123); process.poll.return_value = None
            manager.client.post = Mock(return_value=Mock())
            with patch('subprocess.Popen',return_value=process) as start, patch('robol2l_deploy.providers.services.ensure_local_services'):
                result = manager.start('franky', desk_credentials=CREDS)
                self.assertEqual(start.call_args.kwargs['env']['FRANKA_DESK_PASSWORD'], CREDS['password'])
                self.assertNotIn(CREDS['password'], str(start.call_args.args))
                self.assertNotIn('--hardware-motion', start.call_args.args[0])
                self.assertNotIn(CREDS['password'], json.dumps(result))
                for path in Path(directory).rglob('*'):
                    if path.is_file():
                        self.assertNotIn(CREDS['password'], path.read_text())
                        self.assertNotIn(CREDS['username'], path.read_text())
                manager.record['active']=False; manager.process=None
                manager.start('mock')
                self.assertNotIn('FRANKA_DESK_PASSWORD', start.call_args.kwargs['env'])
                self.assertNotIn('FRANKA_DESK_USERNAME', start.call_args.kwargs['env'])

    def test_existing_runtime_updates_without_restarting_or_exposing_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = HarnessLauncher(directory, 'config/reference/station.json')
            manager.record={'backend':'franky','url':'http://127.0.0.1:8771','session_id':'test'}
            state={'running':True,'runtime':{'busy':False,'closed':False},'session':manager.record}
            manager.snapshot=Mock(return_value=state)
            manager.client.post=Mock(return_value=Mock(ok=True))
            with patch.object(manager,'stop') as stop, patch.object(manager,'start') as start:
                manager.connect('franky', CREDS)
                stop.assert_not_called(); start.assert_not_called()
            call=manager.client.post.call_args
            self.assertTrue(call.args[0].endswith('/desk-credentials'))
            self.assertEqual(call.kwargs['json'], CREDS)
            self.assertNotIn(CREDS['password'], json.dumps(manager.record))
            state['runtime']['busy']=True
            manager.client.post.reset_mock()
            with self.assertRaisesRegex(ValueError,'station_busy'): manager.connect('franky',CREDS)
            manager.client.post.assert_not_called()

    def test_runtime_credential_route_is_memory_only(self):
        from experiment_player.server import Server, handler
        from experiment_player.core import Console
        from robol2l_deploy.web import hardware_handler
        from robol2l_deploy.runtime import StationRuntime
        from robol2l_deploy.adapters.mock import MockAdapter
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=False):
            runtime=StationRuntime(MockAdapter(),Path(directory)/'hw')
            console=Console(Path(directory)/'console')
            server=Server(('127.0.0.1',0),hardware_handler(handler(console),runtime))
            thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            try:
                url='http://127.0.0.1:%d/api/hardware/desk-credentials'%server.server_port
                body=json.dumps(CREDS).encode()
                with self.assertRaises(HTTPError): urlopen(Request(url,data=body),timeout=3)
                with urlopen(Request(url,data=body,headers={'X-Console-Request':'1','Content-Type':'application/json'}),timeout=3) as response:
                    self.assertEqual(json.load(response), {'configured':True})
                with patch.object(runtime.adapter, 'release_desk_control', create=True) as release:
                    with urlopen(Request(url,data=body,headers={'X-Console-Request':'1','Content-Type':'application/json'}),timeout=3) as repeated:
                        self.assertEqual(json.load(repeated), {'configured':True})
                    release.assert_not_called()
                self.assertEqual(os.environ['FRANKA_DESK_PASSWORD'], CREDS['password'])
                self.assertEqual(runtime.adapter.executions,0)
                self.assertFalse(runtime.allow_motion)
                for p in Path(directory).rglob('*'):
                    if p.is_file() and p.suffix in ('.json','.jsonl','.log'):
                        self.assertNotIn(CREDS['password'],p.read_text())
            finally:
                server.shutdown(); server.server_close();thread.join(2);runtime.close();console.shutdown()

    def test_launcher_http_forwards_credentials_without_echo(self):
        from experiment_player.server import Server, handler
        from experiment_player.core import Console
        with tempfile.TemporaryDirectory() as directory:
            console=Console(Path(directory)/'console')
            manager=Mock(); manager.connect.return_value={'running':True,'session':{'url':'http://127.0.0.1:8771'}}
            server=Server(('127.0.0.1',0),launcher_handler(handler(console),manager))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                request=Request('http://127.0.0.1:%d/api/launcher/connect'%server.server_port,
                    data=json.dumps({'backend':'franky','desk_credentials':CREDS}).encode(),
                    headers={'X-Console-Request':'1','Content-Type':'application/json'})
                with urlopen(request,timeout=3) as response:
                    self.assertNotIn(CREDS['password'],response.read().decode())
                manager.connect.assert_called_once_with('franky',CREDS)
            finally: server.shutdown();server.server_close();thread.join(2);console.shutdown()
