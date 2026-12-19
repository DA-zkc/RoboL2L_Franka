"""No-device acceptance for the FR3 deployment. No model credentials are used."""
from contextlib import contextmanager
import io
from pathlib import Path
import socket
import subprocess
import sys
import os
import tempfile
import threading
import time
from zipfile import ZipFile

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment_player.core import Console
from experiment_player.server import Server, handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler


def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def wait(get, *, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = get()
            if result:
                return result
        except requests.ConnectionError:
            pass
        time.sleep(.05)
    raise RuntimeError('local software fixture did not become ready')


@contextmanager
def entrypoint(command, log):
    env = dict(os.environ, ROBOL2L_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE='1')
    with log.open('wb') as stream:
        proc = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        try:
            yield
        except Exception:
            print(log.read_text(errors='replace')[-8000:], file=sys.stderr)
            raise
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def check_launcher(root, client):
    public, device = port(), port()
    while device == public:
        device = port()
    args = ['--port', str(public), '--runtime-port', str(device), '--data-dir',
            str(root/'launcher'), '--station', str(root/'no-workcell.json')]
    entry = (['bash', 'scripts/start-studio.sh'] if sys.platform == 'linux' else
             [sys.executable, '-m', 'robol2l_deploy.launcher'])
    base = f'http://127.0.0.1:{public}'
    with entrypoint(entry+args, root/'launcher.log'):
        state = wait(lambda: client.get(base+'/api/launcher/state', timeout=3).json())
        assert not state['running'] and state['runtime'] is None
        assert state['modes'] == ['mock', 'franky'] and not state['resumes_automatically']
        page = client.get(base+'/', timeout=3)
        page.raise_for_status()
        assert '/launcher.js' in page.text and 'panda_py' not in page.text
        # Never select the physical backend in a test.
        live = client.post(base+'/api/launcher/start', json={'backend':'mock'}, timeout=20)
        live.raise_for_status()
        session = live.json()
        assert session['session']['backend'] == 'mock'
        try:
            url = f'http://127.0.0.1:{device}/studio'
            studio = client.get(url, timeout=5)
            studio.raise_for_status()
            assert 'data-station="operator"' in studio.text
        finally:
            stopped = client.post(base+'/api/launcher/stop', json={'confirmed': True}, timeout=45)
            stopped.raise_for_status()
            assert not stopped.json()['running']
    print('PASS launcher, Mock Studio, safe shutdown; Franky is the only physical mode')


def check_run(root, client):
    console = Console(root/'console')
    runtime = StationRuntime(MockAdapter(), root/'runtime')
    http = Server(('127.0.0.1', 0), hardware_handler(handler(console), runtime, experiment_root=root/'runs'))
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    api = f'http://127.0.0.1:{http.server_port}/api/hardware/experiment'
    def post(step, payload, expected=200):
        result = client.post(f'{api}/{step}', json=payload, timeout=10)
        assert result.status_code == expected, (step, result.status_code, result.text)
        return result.json()
    try:
        library = post('skills', {'markdown_files': [
            {'name':'reference.md','content':'# Reference\nCheck measured evidence before reporting success.'}]})
        assert library['file_count'] == 1
        post('settings', {'mode':'fixture'})
        post('start', {'goal':'Mock reach', 'criteria':'Fixture pose reached', 'confirmed':True}, 202)
        def settled():
            state = client.get(api+'/state', timeout=3).json()
            return state if state.get('session_id') and not state['busy'] else None
        session = wait(settled)['session_id']
        archive = client.get(api+'/export', params={'id':session}, timeout=10)
        archive.raise_for_status()
        assert archive.headers['Content-Type'].startswith('application/zip')
        with ZipFile(io.BytesIO(archive.content)) as z:
            assert z.testzip() is None
            assert session+'/experiment.json' in z.namelist()
        post('end', {'session_id':session})
    finally:
        http.shutdown()
        http.server_close()
        thread.join(timeout=5)
        runtime.close()
        console.shutdown()
    print('PASS fixture Meta import, run and verified ZIP export')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='fr3-release-smoke-') as temp, requests.Session() as client:
        client.trust_env = False
        client.headers['X-Console-Request'] = '1'
        check_launcher(Path(temp), client)
        check_run(Path(temp), client)
