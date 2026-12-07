"""Only mock resources under a TemporaryDirectory. Both servers bind ephemeral loopback ports."""
from pathlib import Path
from http.server import ThreadingHTTPServer
import json, sys, tempfile, threading
from studio_preview.server import Handler
from franka_player.core import Console
from franka_player.server import Server,handler
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.runtime import StationRuntime
from robol2l_deploy.web import hardware_handler
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);rt=StationRuntime(MockAdapter(),root/'rt');console=Console(root/'console')
    native=Server(('127.0.0.1',0),hardware_handler(handler(console),rt))
    preview=ThreadingHTTPServer(('127.0.0.1',0),Handler);preview.demo=True
    for x in (native,preview):threading.Thread(target=x.serve_forever,daemon=True).start()
    print(json.dumps([native.server_port,preview.server_port]),flush=True)
    try:sys.stdin.readline()
    finally:
        for x in (native,preview):x.shutdown();x.server_close()
        rt.close();console.shutdown()
