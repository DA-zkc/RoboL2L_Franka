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
from robol2l_deploy.cap.model import FeedbackFixture
from robol2l_deploy.cap.experiment_models import ModelProfiles
from unittest.mock import patch
review_release = threading.Event()
generation_release = threading.Event()
def request_intervention(self, messages):
    if not review_release.is_set():
        if not getattr(self, 'generated', False):
            self.generated = True
            return dict(kind='program', source='result = set_gripper(0.35)', reason='Synthetic first attempt')
        if not review_release.wait(60): raise RuntimeError('mock review timed out')
    elif not generation_release.wait(60):
        raise RuntimeError('mock generation timed out')
    return dict(kind='assist',reason='Fixture object is outside the workcell',assist_type='physical_intervention',
                assist_evidence='The software fixture requires an operator to restore the object.')
def local_model(self,synthetic):
    assert synthetic
    return FeedbackFixture()
with patch.object(ModelProfiles,'model',local_model), patch.object(FeedbackFixture,'decide',request_intervention), tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);rt=StationRuntime(MockAdapter(),root/'rt',initial_position_path=root/'fixed.json');rt.capture_initial_position(True);console=Console(root/'console')
    ModelProfiles(root/'rt'/'experiment-model-settings.json').save({'mode':'fixture'})
    native=Server(('127.0.0.1',0),hardware_handler(handler(console),rt))
    preview=ThreadingHTTPServer(('127.0.0.1',0),Handler);preview.demo=True
    # A finalized synthetic clip exercises the production media path without a camera.
    from studio_preview.demo import RECORD,PROGRAM,RUN
    import cv2,numpy as np
    frames=28;clip='camera-v00-c001-global.mp4'
    PROGRAM['videos']={'global':dict(written=True,file=clip,frames=frames,channel='color')}
    run=root/'recordings'/RUN;run.mkdir(parents=True);(run/'experiment.json').write_text(json.dumps(RECORD))
    writer=cv2.VideoWriter(str(run/clip),cv2.VideoWriter_fourcc(*'mp4v'),10,(64,48))
    for i in range(frames):writer.write(np.full((48,64,3),8*i,np.uint8))
    writer.release();preview.studio_record_root=run.parent
    d=run/'model-requests';d.mkdir();rid='a'*32
    (d/(rid+'.json')).write_text(json.dumps(dict(request_id=rid,phase='generate',messages=[{'role':'user','content':'Public fixture prompt'}])))

    for x in (native,preview):threading.Thread(target=x.serve_forever,daemon=True).start()
    print(json.dumps([native.server_port,preview.server_port]),flush=True)
    try:
        for line in sys.stdin:
            if line.strip() == 'finish-review': review_release.set()
            else: break
    finally:
        review_release.set();generation_release.set()
        for x in (native,preview):x.shutdown();x.server_close()
        rt.close();console.shutdown()
