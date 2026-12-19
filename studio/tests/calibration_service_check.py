# Fixture-only HTTP checks. Neither maintenance service instantiates a hardware reader.
import os, sys, threading, tempfile, json, http.client, time
from pathlib import Path
from http.server import ThreadingHTTPServer
project=Path(__file__).resolve().parents[2]
if len(sys.argv)>1:
 root=Path(sys.argv[1]).resolve()
 sys.path[:0]=[str(root),str(root/'tools')]
else:
 root=project/'robol2l_deploy/platforms/franka/calibration'
 os.environ['FR3_CALIBRATION_ROOT']=str(root)
 os.environ['FR3_CALIBRATION_UI']=str(project/'studio/maintenance')
 sys.path[:0]=[str(project),str(root),str(project/'studio/maintenance/services')]
import calibration_panel as g, wrist_calibration_panel as w
for mod in (g,w):
 with tempfile.TemporaryDirectory() as folder:
  app=mod.App(False) if mod is g else mod.App(False,runs=folder)
  app.folder=Path(folder);app.session={'id':'fixture','status':'collecting','heldout_samples':[],'rows':[],'candidate':None,'board_config':g.read(root/'config/board.json')}
  app.stage_result({'joint_rms_px':.42})
  server=ThreadingHTTPServer(('127.0.0.1',0),mod.Handler);server.app=app
  threading.Thread(target=server.serve_forever,daemon=True).start()
  def req(method,url,body=None):
   con=http.client.HTTPConnection('127.0.0.1',server.server_port);con.request(method,url,json.dumps(body) if body is not None else None);r=con.getresponse();raw=r.read();con.close();return r.status,json.loads(raw)
  try:
   code,st=req('GET','/api/status');assert code==200 and st['explicit_save'] and st['result']['joint_rms_px']==.42
   data=dict(session='fixture',draft=st['draft_id'],state_key=st['state_key']);assert req('POST','/api/save',dict(data,state_key='stale'))[0]==409
   assert req('POST','/api/save',data)[0]==202
   for _ in range(100):
    if not app.busy:break
    time.sleep(.01)
   code,st=req('GET','/api/status');assert st['draft_id'] is None and st['session']['candidate'],st
   assert req('POST','/api/save',data)[0]==409
   assert req('GET','/api/candidate?session=fixture&sha256=old')[0]==409
   assert req('GET','/api/candidate?session=fixture&sha256='+st['session']['candidate_sha256'])==(200,{'joint_rms_px':.42})
   print('PASS',mod.__name__,'stale session, explicit save, digest-bound download')
  finally:server.shutdown();server.server_close();app.close()
