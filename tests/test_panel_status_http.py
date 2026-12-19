"""Browser status and JPEG previews inside a disposable mock station."""
import http.client
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from robol2l_deploy.cap.experiment import ExperimentController
from pathlib import Path
from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler


class PanelStatusHTTP(unittest.TestCase):
    def test_busy_snapshot_does_not_queue_behind_writer_or_take_device_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = StationRuntime(MockAdapter(), Path(directory)/'runtime')
            console = Console(Path(directory)/'console')
            instances = []
            def controller(*args, **kwargs):
                instances.append(ExperimentController(*args, **kwargs))
                return instances[-1]
            with patch('robol2l_deploy.cap.experiment.ExperimentController', side_effect=controller):
                server = Server(('127.0.0.1', 0), hardware_handler(handler(console), runtime))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            def get(path, poll=False):
                conn = http.client.HTTPConnection(*server.server_address, timeout=2)
                try:
                    conn.request('GET','/api/hardware/'+path, headers={'X-Status-Poll':'1'} if poll else {})
                    res = conn.getresponse()
                    return res.status, dict(res.getheaders()), res.read()
                finally:
                    conn.close()
            try:
                with runtime._mutex:
                    code, headers, data = get('state', True)
                    self.assertEqual((code,json.loads(data)['error']), (503,'status_sample_busy'))
                    self.assertIn('snapshot;dur=',headers['Server-Timing'])
                with instances[0].lock:
                    code,headers,data = get('experiment/state',True)
                    self.assertEqual((code,json.loads(data)['error']), (503,'status_sample_busy'))
                    self.assertEqual(get('state',True)[0],200)
                with runtime.program_lease():
                    for path in ('state','experiment/state'):
                        self.assertEqual(get(path, True)[0],200)
                self.assertEqual(get('state')[0],200)
                for depth in (0,1):
                    code,headers,jpeg = get('stream?camera=global&depth=%s&single=1'%depth)
                    self.assertEqual(code,200)
                    self.assertTrue(headers['Content-Type'].startswith('image/jpeg'))
                    self.assertEqual(int(headers['Content-Length']),len(jpeg))
                    self.assertEqual(jpeg[:2],b'\xff\xd8')
                    self.assertEqual(jpeg[-2:],b'\xff\xd9')
                self.assertFalse(runtime.adapter.executions)
                self.assertFalse(runtime.jobs)
            finally:
                server.shutdown();server.server_close();thread.join(2);runtime.close();console.shutdown()
