"""Same-origin typed jobs and camera streams for the station workbench."""
import json
import time
import os
import threading
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import cv2
import numpy as np
from robol2l_deploy.runtime import public

ASSETS=Path(__file__).with_name('web')

def hardware_handler(base,runtime,model_config=None,cap_controller=None,experiment_root=None):
    from robol2l_deploy.cap.session import CapController
    cap = cap_controller or CapController(runtime)
    from robol2l_deploy.operator import OperatorConsole
    operator = OperatorConsole(runtime, cap)
    control_lock = threading.RLock()
    model_test_lock = threading.Lock()
    from robol2l_deploy.cap.experiment import ExperimentController
    from robol2l_deploy.cap.experiment_models import ModelProfiles
    from robol2l_deploy.cap.skills import SkillLibrary
    from robol2l_deploy.cap.task_presets import TaskPresets
    experiment_root = Path(experiment_root) if experiment_root else runtime.directory
    profiles = ModelProfiles(experiment_root/'experiment-model-settings.json', model_config)
    skills = SkillLibrary(experiment_root/'skills')
    presets = TaskPresets(experiment_root/'task-presets.json')
    experiment = ExperimentController(runtime, lambda: profiles.model(runtime.adapter.synthetic),
                                      experiment_root/'experiments', skills=skills)
    model_choice_path = runtime.directory / 'cap-model.json'

    def model_choice():
        if model_choice_path.exists():
            return json.loads(model_choice_path.read_text())['mode']
        return 'fixture' if runtime.adapter.synthetic else 'configured'

    def make_model(mode):
        from robol2l_deploy.cap.model import FeedbackFixture, ConfiguredModel
        if mode=='fixture':return FeedbackFixture()
        if mode=='configured' and model_config is not None:
            model=ConfiguredModel(model_config())
            if not os.environ.get(model.config['api_key_env']):raise ValueError('api_key_missing')
            return model
        if mode=='codex':
            from robol2l_deploy.cap.official_agent import CodexPlanAgent
            from robol2l_deploy.cap.codex_model import configuration
            return profiles.with_station_proxy(CodexPlanAgent(**configuration()))
        raise ValueError('model_not_configured')

    def run_cap(model,task,*,authorization=None,probe_distance_m=.004,continuation=None,message=''):
        from robol2l_deploy.physical import authorize, revoke
        with control_lock:
            if experiment.active():raise ValueError('experiment_active_end_before_starting_cap')
            operator.idle()
            if runtime.describe()['busy']:raise ValueError('station_busy')
            if continuation:
                from robol2l_deploy.cap.continuation import RESUMABLE
                previous=cap.stored_session(continuation)
                if previous['status'] not in RESUMABLE:raise ValueError('cap_not_continuable')
                if runtime.faulted:raise ValueError('runtime_fault_latched')
                if runtime.paused:runtime.pause(False)
            if authorization:
                with runtime.program_lease():
                    runtime.get_observation()
                    authorize(runtime,task.context.task_name,authorization,
                        probe_distance_m=probe_distance_m,require_probe=False,continuing=bool(continuation))
            try:
                accepted=cap.continue_session(model,task,continuation,message) if continuation else cap.start(model,task)
            except Exception:
                if authorization:revoke(runtime)
                raise
            if authorization:
                active_thread,policy=cap.thread,runtime.physical_session
                def finish():
                    active_thread.join()
                    with control_lock:
                        if runtime.physical_session is policy:revoke(runtime)
                threading.Thread(target=finish,daemon=True).start()
            return accepted

    def artifact_paths():
        return sorted([path for group in ('perception','operator')
            for path in (runtime.directory/group).glob('*/*')
            if path.is_file() and path.suffix in ('.png','.npz','.json')],
            key=lambda p:p.stat().st_mtime,reverse=True)[:120]
    from uuid import uuid4
    instance_id = os.environ.get('ROBOL2L_MANAGED_SESSION') or uuid4().hex
    from robol2l_deploy.platforms.franka.panel_presence import PanelPresence
    presence = PanelPresence()
    desk = getattr(runtime.adapter, '_desk_control', None)
    desk_caller = threading.local()
    if desk is not None:
        def caller_present():
            key=getattr(desk_caller,'page',None)
            return presence.contains(key) if key is not None else presence.present()
        desk.panel_present = caller_present

    def watch_pages():
        paused = False
        while not runtime.closed:
            time.sleep(.5)
            if presence.present() or not presence.cleanup_pending:
                continue
            with control_lock:
                if runtime.closed or not presence.cleanup_pending: continue
                if desk is None:
                    presence.cleaned()
                    continue
                if not paused:
                    if experiment.busy(): experiment.stop.set()
                    if cap.thread and cap.thread.is_alive(): cap.pause()
                    if runtime.allow_motion or runtime.describe()['busy'] or experiment.busy():
                        runtime.pause(True)
                        operator.revoke()
                    runtime.event('last_control_page_closed', reason=presence.cleanup_reason)
                    paused = True
                try:
                    if desk is not None and desk.desk is not None:
                        result = runtime.release_desk_control()
                        if not result.get('control_release_confirmed'): continue
                    presence.cleaned()
                    paused = False
                except Exception:
                    # The current operation may still own the Runtime lease.
                    # Keep cleanup pending until a remote release can be verified.
                    pass
    threading.Thread(target=watch_pages, daemon=True, name='desk-panel-ownership').start()
    class Handler(base):
        def end_headers(self):
            if hasattr(self, '_status_started'):
                self.send_header('Server-Timing', f'snapshot;dur={(time.monotonic()-self._status_started)*1000:.1f}')
            self.send_header('X-Runtime-Id', instance_id)
            super().end_headers()

        def do_GET(self):
            parsed=urlparse(self.path);route=parsed.path
            if route not in ('/hardware.js','/hardware.css','/cap-chat.js','/experiment.js') and not route.startswith('/api/hardware/'):
                return super().do_GET()
            if not self.trusted():return self.send(403,{'error':'origin_rejected'})
            try:
                if route in ('/hardware.js','/hardware.css','/cap-chat.js','/experiment.js'):
                    name,kind={'/hardware.js':('app.js','text/javascript'),'/hardware.css':('style.css','text/css'),'/cap-chat.js':('cap-chat.js','text/javascript'),'/experiment.js':('experiment.js','text/javascript')}[route]
                    page=(ASSETS/name).read_bytes()
                    return self.send(200,page,kind)
                if route in ('/api/hardware/state', '/api/hardware/experiment/state'):
                    self._status_started = time.monotonic()
                    is_experiment = route.endswith('/experiment/state')
                    lock = experiment.lock if is_experiment else runtime._mutex
                    # Periodic browser reads may skip one sample while a writer owns
                    # the lock. Job receipt readers retain their blocking semantics.
                    if not lock.acquire(timeout=.15 if self.headers.get('X-Status-Poll') == '1' else -1):
                        return self.send(503, {'error':'status_sample_busy'})
                    try:
                        value = experiment.snapshot() if is_experiment else dict(runtime.snapshot(),
                            experiment_busy=experiment.busy(), hand_busy=experiment.desk_busy(), cap_running=bool(cap.thread and cap.thread.is_alive()),
                            session_id=os.environ.get('ROBOL2L_MANAGED_SESSION'))
                    finally:
                        lock.release()
                    return self.send(200,value)
                if route=='/api/hardware/page/live':
                    key=self.headers.get('X-Control-Page')
                    if (self.headers.get('X-Runtime-Id') != instance_id or not presence.contains(key)):
                        return self.send(409, {'error':'panel_lease_expired'})
                    # A browser crash closes this TCP connection even if pagehide never ran.
                    # Client heartbeats separately bound a silent network partition.
                    import select
                    self.close_connection=True
                    self.send_response(200)
                    self.send_header('Content-Type','text/event-stream')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('Connection','close')
                    self.end_headers()
                    try:
                        while not runtime.closed and presence.contains(key):
                            self.wfile.write(b': live\n\n')
                            self.wfile.flush()
                            if select.select([self.connection],[],[],2)[0]: break
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally: presence.disconnected(key)
                    return
                if route=='/api/hardware/agent-activity' and parsed.query=='scope=cap':
                    with cap.lock:
                        session=cap.session
                        model=session.model if session is not None else None
                        if (session and cap.thread and cap.thread.is_alive() and not session.stop.is_set()
                                and (getattr(model,'agent_trace',{}) or {}).get('status')=='running'):
                            return self.send(200,dict(session_id=session.directory.name,**getattr(model,'live_tool',{})))
                    return self.send(200,{})
                if route=='/api/hardware/agent-activity':
                    return self.send(200, experiment.current_agent_activity())
                if route=='/api/hardware/device-reading':
                    with control_lock:
                        if experiment.desk_busy() or (cap.thread and cap.thread.is_alive()):
                            return self.send(409, {'error':'station_busy'})
                        with runtime.lease():
                            state = runtime.read_experiment_start_state()
                            return self.send(200,dict(robot_state=public(state), generation=runtime.job_generation,
                                                      checked_at_s=runtime.connection['checked_at_s']))
                if route=='/api/hardware/experiment/settings':return self.send(200,profiles.public())
                if route=='/api/hardware/experiment/skills':return self.send(200,skills.describe())
                if route=='/api/hardware/experiment/presets':return self.send(200,presets.public())
                if route=='/api/hardware/experiment/records':return self.send(200,{'records':experiment.records()})
                if route=='/api/hardware/experiment/record':
                    return self.send(200,experiment.record(parse_qs(parsed.query)['id'][0]))
                if route in ('/api/hardware/experiment/requests','/api/hardware/experiment/request','/api/hardware/experiment/initial-image'):
                    from studio.evidence import evidence
                    query=parse_qs(parsed.query)
                    value,mime=evidence(experiment.directory,query['id'][0],route.rsplit('/',1)[-1],query.get('file',[None])[0])
                    return self.send(200,value,mime)
                if route=='/api/hardware/experiment/video':
                    query=parse_qs(parsed.query)
                    session=query['session'][0];name=query['file'][0]
                    for part in (session,name):
                        if Path(part).name!=part:raise ValueError('invalid_experiment_video')
                    if not name.endswith('.mp4'):raise ValueError('invalid_experiment_video')
                    path=experiment.directory/session/name
                    if not path.is_file():raise ValueError('experiment_video_not_found')
                    return self.send(200,path.read_bytes(),'video/mp4')
                if route=='/api/hardware/experiment/export':
                    name=parse_qs(parsed.query)['id'][0]
                    import shutil, tempfile
                    with tempfile.TemporaryFile() as archive:
                        experiment.archive(name, output=archive)
                        size = archive.tell()
                        archive.seek(0)
                        self.send_response(200)
                        self.send_header('Content-Type', 'application/zip')
                        self.send_header('X-Content-Type-Options', 'nosniff')
                        self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'")
                        self.send_header('Content-Length', str(size))
                        self.send_header('Cache-Control', 'no-store')
                        self.end_headers()
                        try:
                            shutil.copyfileobj(archive, self.wfile, 256 * 1024)
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                    return
                if route=='/api/hardware/experiment/image':
                    query=parse_qs(parsed.query)
                    session=query['session'][0];name=query['file'][0]
                    current=experiment.snapshot()
                    if session!=current.get('session_id') or Path(name).name!=name or not name.endswith('.jpg'):
                        raise ValueError('invalid_experiment_image')
                    return self.send(200,(experiment.directory/session/name).read_bytes(),'image/jpeg')
                if route=='/api/hardware/initial-position':return self.send(200,runtime.initial_position_status())
                if route=='/api/hardware/cap/state':return self.send(200,public(cap.snapshot()))
                if route=='/api/hardware/cap/turn':
                    query=parse_qs(parsed.query)
                    return self.send(200,public(cap.turn_detail(query['session'][0],int(query['turn'][0]))))
                if route=='/api/hardware/operator':return self.send(200,operator.describe())
                if route=='/api/hardware/services':
                    import requests
                    from robol2l_deploy.providers.perception import configuration
                    config=configuration();services={}
                    client=requests.Session();client.trust_env=False
                    for name,key in (('SAM3','sam3_url'),('Contact-GraspNet','graspnet_url')):
                        try:
                            response=client.get(config[key].rstrip('/')+'/healthz',timeout=2)
                            value=response.json();services[name]=dict(ready=response.ok and value.get('weights_loaded') is True,details=value)
                        except Exception:services[name]=dict(ready=False,message_zh='服务未启动或模型未加载')
                    cfg=model_config() if model_config else {}
                    from robol2l_deploy.cap.codex_model import availability
                    return self.send(200,dict(perception=services,selected_model=model_choice(),codex=availability(),model=dict(model=cfg.get('model'),base_url=cfg.get('base_url'),reasoning=cfg.get('reasoning'),key_loaded=bool(os.environ.get(cfg.get('api_key_env','ROBOT_MODEL_API_KEY'))))))
                if route=='/api/hardware/session':return self.send(200,dict(
                    session_id=os.environ.get('ROBOL2L_MANAGED_SESSION'),
                    monitor_control_page=desk is not None, page_handoff=True, page_registration_retry=True, fault_mode_policy="operator_only", preview_single_frame=True, launcher_url=os.environ.get('ROBOL2L_LAUNCHER_URL','http://127.0.0.1:8770'),
                    backend=runtime.adapter.describe().get('robot_backend','mock'),
                    busy=runtime.describe()['busy'],closed=runtime.closed,
                    cap_running=bool((cap.thread and cap.thread.is_alive()) or experiment.active())))
                if route=='/api/hardware/evidence':
                    path=runtime.directory/'events.jsonl'
                    events=[json.loads(line) for line in path.read_text().splitlines()[-100:]] if path.exists() else []
                    return self.send(200,dict(events=events,artifacts=[str(p.relative_to(runtime.directory)) for p in artifact_paths()]))
                query=parse_qs(parsed.query)
                if route=='/api/hardware/artifact':
                    path=(runtime.directory/query['path'][0]).resolve()
                    if path not in [p.resolve() for p in artifact_paths()]:raise ValueError('artifact_not_registered')
                    return self.send(200,path.read_bytes(),{'.png':'image/png','.npz':'application/octet-stream','.json':'text/plain'}[path.suffix])
                if route in ('/api/hardware/stream','/api/hardware/image'):
                    name=query['camera'][0];depth=query.get('depth',['0'])[0]=='1'
                    def encode():
                        if route.endswith('/image'):
                            stamp,obs,binding=runtime.observations[query['observation'][0]]
                            cam=obs.cameras[name];rgb,d=cam.rgb,cam.depth_m
                        else:
                            f=runtime.adapter.cameras[name].latest();rgb,d=f.rgb,f.depth_m
                        bgr=cv2.applyColorMap(np.uint8(np.clip(d/2,0,1)*255),cv2.COLORMAP_TURBO) if depth else cv2.cvtColor(rgb,cv2.COLOR_RGB2BGR)
                        ok,data=cv2.imencode('.jpg',bgr)
                        if not ok:raise ValueError('image_encode_failed')
                        return data.tobytes()
                    first=encode()
                    if route.endswith('/image') or query.get('single') == ['1']:return self.send(200,first,'image/jpeg')
                    self.send_response(200);self.send_header('Content-Type','multipart/x-mixed-replace; boundary=frame');self.send_header('Cache-Control','no-store');self.end_headers()
                    try:
                        data=first
                        while not runtime.closed:
                            self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(data)).encode()+b'\r\n\r\n'+data+b'\r\n');self.wfile.flush()
                            time.sleep(.1);data=encode()
                    except (BrokenPipeError,ConnectionError,TimeoutError,RuntimeError):pass
                    return
                return self.send(404,{'error':'not_found'})
            except (BrokenPipeError, ConnectionResetError):
                return
            except Exception as error:
                from robol2l_deploy.localization import chinese_error
                from robol2l_deploy.cameras import CameraUnavailable
                details={'camera_failure':error.details()} if isinstance(error,CameraUnavailable) else {}
                return self.send(409,{'error':str(error),'message_zh':chinese_error(error),**details})
        def do_POST(self):
            route=urlparse(self.path).path
            if not route.startswith('/api/hardware/'):return super().do_POST()
            if not self.trusted() or self.headers.get('X-Console-Request')!='1':return self.send(403,{'error':'origin_rejected'})
            session_id=os.environ.get('ROBOL2L_MANAGED_SESSION')
            if (self.headers.get('X-Runtime-Id', instance_id) != instance_id or
                    session_id and self.headers.get('X-Session-Id') != session_id):
                return self.send(409,{'error':'session_changed; reopen the control panel'})
            if route.startswith('/api/hardware/page/'):
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    if not 0 < size <= 256: raise ValueError('invalid_body_size')
                    data = json.loads(self.rfile.read(size))
                    if self.headers.get('X-Runtime-Id') != instance_id: raise ValueError('session_changed')
                    action = route.rsplit('/',1)[1]
                    fields = {'open': set(), 'attach': set(), 'resume': {'handoff'}, 'pulse': {'page'}, 'close': {'page'}}
                    if not isinstance(data, dict) or action not in fields:
                        raise ValueError('invalid_page_request')
                    shape=set(data)
                    if action in ('attach','resume') and 'request_id' in shape:
                        if not isinstance(data['request_id'],str): raise ValueError('invalid_page_request')
                        shape.remove('request_id')
                    if shape != fields[action]:
                        raise ValueError('invalid_page_request')
                    key = data.get('handoff') if action == 'resume' else data.get('page')
                    if fields[action] and (not isinstance(key, str) or not key):
                        raise ValueError('invalid_page_request')
                    value = presence.update(action, key, request_id=data.get('request_id'))
                    if desk is None and presence.cleanup_pending: presence.cleaned()
                    return self.send(200,value)
                except (TypeError,ValueError) as error:
                    return self.send(409,{'error':str(error)})
            # A model probe never holds the robot control lock or changes the
            # experiment. In particular, it must not delay Pause or Stop.
            if route in ('/api/hardware/experiment/test-api', '/api/hardware/experiment/test-codex'):
                if not model_test_lock.acquire(blocking=False):
                    return self.send(409, {'error': 'model_test_busy'})
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 4096:
                        raise ValueError('invalid_body_size')
                    body = json.loads(self.rfile.read(length))
                    if route.endswith('/test-codex'):
                        if body != {} or profiles.read()['mode'] != 'codex':
                            raise ValueError('invalid_model_test')
                        from robol2l_deploy.cap.official_agent import CodexPlanAgent, AGENT_ERRORS
                        try:
                            agent = profiles.model(False)
                            if not isinstance(agent, CodexPlanAgent): raise ValueError('invalid_model_test')
                            result = dict(ok=agent.probe(), model=agent.model,
                                          station_proxy=bool(getattr(agent, 'station_proxy', None)))
                        except (RuntimeError, ValueError) as error:
                            code = str(error)
                            result = dict(ok=False, code=code if code in AGENT_ERRORS | {
                                'model_proxy_failed','model_request_timeout','model_connection_failed',
                                'codex_chatgpt_login_required'} else 'model_test_failed')
                    else:
                        result = profiles.test_api(body)
                    return self.send(200, result)
                except (ValueError, TypeError):
                    return self.send(400, {'error': 'invalid_model_test'})
                finally:
                    model_test_lock.release()
            control_lock.acquire()
            try:
                length=int(self.headers.get('Content-Length','0'))
                if length<=0:raise ValueError('invalid_body_size')
                body=json.loads(self.rfile.read(length))
                page_id = self.headers.get('X-Control-Page')
                needs_control_page = (route in ('/api/hardware/unlock','/api/hardware/desk-control/release')
                                      or route == '/api/hardware/desk-operation' and body.get('action') != 'status')
                if desk is not None and (page_id or needs_control_page):
                    if not presence.contains(page_id): raise ValueError('live_control_page_required')
                    desk_caller.page=page_id
                generation = self.headers.get('X-Job-Generation')
                if generation is not None and generation != str(runtime.job_generation):
                    raise ValueError('experiment_session_changed')
                # Keep human/manual dispatch and the two agent runners mutually exclusive.
                recovery_access = route in ('/api/hardware/desk-operation', '/api/hardware/desk-control/release',
                                            '/api/hardware/unlock') and not experiment.desk_busy()
                if route == '/api/hardware/manual/action' and body.get('action') == 'gripper':
                    recovery_access = not experiment.desk_busy()
                review_read = (route == '/api/hardware/desk-operation' and body == {'action':'status'}
                               and bool(experiment.review_token))
                review_action = route == '/api/hardware/experiment/review-action'
                if experiment.busy() and not (recovery_access or review_read or review_action) and route not in ('/api/hardware/experiment/pause','/api/hardware/experiment/end','/api/hardware/pause'):
                    raise ValueError('experiment_busy')
                if route.startswith('/api/hardware/experiment/'):
                    action=route.rsplit('/',1)[-1]
                    with control_lock:
                        if action=='end' and set(body) in ({'session_id'}, {'session_id','expected_replay_id'}):
                            experiment.end(**body);return self.send(200,experiment.snapshot())
                        operator.idle()
                        if action=='review-action' and set(body)-{'arguments'}=={'session_id','review_token','action','request_id','confirmed'}:
                            if (not presence.contains(page_id) or self.headers.get('X-Runtime-Id')!=instance_id
                                    or generation!=str(runtime.job_generation)
                                    or self.headers.get('X-Experiment-Id')!=body['session_id']):
                                raise ValueError('live_control_page_required')
                            return self.send(202,experiment.review_action(operator=operator, **body))
                        if action=='idle-reset' and set(body)=={'request_id','confirmed','target_sha256','reset_speed_factor'}:
                            if (not presence.contains(page_id) or self.headers.get('X-Runtime-Id')!=instance_id
                                    or generation!=str(runtime.job_generation)
                                    or self.headers.get('X-Experiment-Id')!=(experiment.state or {}).get('session_id','')):
                                raise ValueError('Reopen the current Studio control tab and confirm the reset again.')
                            return self.send(202,experiment.idle_reset(operator, **body))
                        if action=='capture-next-position' and {'confirmed'} <= set(body) <= {'confirmed','use_current_gripper'}:
                            return self.send(200,experiment.capture_next_position(**body))
                        if action=='settings':
                            if experiment.active():raise ValueError('end_experiment_before_changing_model')
                            settings=profiles.save(body)
                            runtime.event('experiment_model_settings_saved',settings=settings)
                            return self.send(200,settings)
                        if action=='delete-profile':
                            if experiment.active():raise ValueError('end_experiment_before_changing_model')
                            settings=profiles.delete(body)
                            runtime.event('experiment_model_profile_deleted',settings=settings)
                            return self.send(200,settings)
                        if action=='skills' and set(body) in ({'name','archive_base64'}, {'markdown_files'}):
                            if experiment.active():raise ValueError('end_experiment_before_changing_skills')
                            if 'markdown_files' in body:
                                value=skills.install_markdown(body['markdown_files'])
                            else:
                                import base64,binascii
                                try:data=base64.b64decode(body['archive_base64'],validate=True)
                                except (binascii.Error,ValueError):raise ValueError('invalid_skill_library_upload')
                                value=skills.install(body['name'],data)
                            runtime.event('experiment_skill_library_installed',
                                          name=value['name'],file_count=value['file_count'],bytes=value['bytes'])
                            return self.send(200,value)
                        if action=='skills-remove' and set(body)<={'confirmed','name'} and body.get('confirmed') is True:
                            if experiment.active():raise ValueError('end_experiment_before_changing_skills')
                            value=skills.remove(body.get('name'))
                            runtime.event('experiment_skill_library_removed',name=body.get('name'))
                            return self.send(200,value)
                        if action=='skills-select' and set(body)=={'name'}:
                            if experiment.active():raise ValueError('end_experiment_before_changing_skills')
                            value=skills.select(body['name'])
                            runtime.event('experiment_skill_library_selected',name=value['active'])
                            return self.send(200,value)
                        if action=='records-delete' and set(body)=={'id','confirmed'}:
                            value=experiment.delete_record(body['id'],body['confirmed'])
                            runtime.event('experiment_record_deleted',experiment_id=body['id'])
                            return self.send(200,value)
                        if action=='records-delete-many' and set(body)=={'ids','confirmed'}:
                            value=experiment.delete_records(body['ids'],body['confirmed'])
                            runtime.event('experiment_records_deleted',count=len(body['ids']))
                            return self.send(200,value)
                        if action=='records-tag' and set(body)<={'ids','tags','confirmed'}:
                            value=experiment.tag_records(body['ids'],body.get('tags',[]),body.get('confirmed',True))
                            runtime.event('experiment_records_tagged',count=len(body['ids']),tags=body.get('tags',[]))
                            return self.send(200,value)
                        if action=='presets':
                            return self.send(200,presets.save(body))
                        if action=='presets-use' and set(body)=={'id'}:
                            return self.send(200,presets.touch(body['id']))
                        if action=='presets-delete':
                            return self.send(200,presets.delete(body))
                        if action=='preview' and set(body)<={'phase','goal','criteria'}:
                            return self.send(200,experiment.preview(**body))
                        if action=='start' and set(body)<={'goal','criteria','confirmed','speed_factor','record_cameras','reset_speed_factor','reference_library','expected_target_sha256'} and {'goal','criteria','confirmed'}<=set(body):
                            if runtime.describe()['busy']:raise ValueError('station_busy')
                            expected = self.headers.get('X-Experiment-Id', '')
                            if expected != (experiment.state or {}).get('session_id',''):
                                raise ValueError('experiment_session_changed')
                            if desk is not None and os.environ.get('FRANKA_DESK_USERNAME') and os.environ.get('FRANKA_DESK_PASSWORD'):
                                # A click is verified even if an external Desk changed after the last UI sample.
                                fresh = runtime.desk_operation('status')
                                if not fresh.get('ok'): raise ValueError(fresh.get('error','desk_status_unavailable'))
                                blocker = fresh['state'].get('start_blocker')
                                if blocker: raise ValueError(blocker)
                            accepted = experiment.start(**body)
                            with operator.lock:
                                operator.references.clear()
                                operator.api.environment.invalidate()
                            return self.send(202,accepted)
                        if action=='replay' and {'session_id','version','confirmed','expected_attempt','expected_replays'}<=set(body)<={'session_id','version','confirmed','expected_attempt','expected_replays','record_global','record_global_depth'}:
                            if runtime.describe()['busy']:raise ValueError('station_busy')
                            return self.send(202,experiment.replay_version(**body))
                        if action=='confirm-reset' and {'session_id','confirmed','note','expected_attempt'}<=set(body)<={'session_id','confirmed','note','expected_attempt','return_authorized'}:
                            if runtime.describe()['busy']:raise ValueError('station_busy')
                            return self.send(202,experiment.confirm_reset(**body))
                        if action=='return' and set(body)=={'session_id','confirmed'}:
                            if runtime.describe()['busy']:raise ValueError('station_busy')
                            return self.send(202,experiment.return_to_initial(**body))
                        if action=='summary' and set(body)=={'session_id','summary'}:
                            return self.send(200,experiment.set_operator_summary(**body))
                        if action=='retry-model' and set(body)=={'session_id','expected_attempt','request_id'}:
                            return self.send(202,experiment.retry_model(**body))
                        if action=='retry-initialization' and set(body)=={'session_id','confirmed','expected_retries'}:
                            return self.send(202,experiment.retry_initialization(**body))
                        if action=='retry-review' and set(body)=={'session_id','expected_attempt'}:
                            return self.send(202,experiment.retry_review(**body))
                        if action=='note' and set(body)=={'session_id','note'}:
                            return self.send(200,experiment.operator_note(**body))
                        if action=='pause' and set(body)=={'session_id'}:
                            experiment.pause(**body);return self.send(200,experiment.snapshot())
                        raise ValueError('invalid_experiment_request')
                if route=='/api/hardware/cap/model' and set(body)=={'mode'}:
                    if body['mode'] not in ('codex','configured','fixture'):raise ValueError('model_not_configured')
                    from robol2l_deploy.cap.storage import write_json
                    with control_lock:
                        write_json(model_choice_path,body)
                        runtime.event('cap_model_selected',mode=body['mode'])
                    return self.send(200,body)
                if route=='/api/hardware/manual/action' and set(body)=={'request_id','action','arguments'}:
                    owner = (experiment.state or {}).get('session_id')
                    return self.send(202,operator.manual_action(**body, record_result=lambda receipt:
                        experiment.record_manual_gripper(owner, body['request_id'], receipt)))
                if route=='/api/hardware/operator/call' and set(body) in ({'request_id','operation','arguments'},{'request_id','operation','arguments','confirmed'}):
                    if 'confirmed' in body and (body['confirmed'] is not True or not presence.contains(page_id)):
                        raise ValueError('live_control_page_required')
                    with control_lock:return self.send(202,operator.submit(**body))
                if route=='/api/hardware/operator/authorize' and set(body)=={'reason','probe_distance_m','confirmed'} and body['confirmed'] is True:
                    with control_lock:return self.send(200,operator.authorize(body['reason'],body['probe_distance_m']))
                if route=='/api/hardware/operator/revoke' and body=={}:
                    return self.send(200,operator.revoke())
                if route=='/api/hardware/session/end' and body=={'confirmed':True}:
                    with control_lock:
                        if experiment.active():raise ValueError('end_experiment_before_disconnecting')
                        operator.idle()
                        operator.revoke()
                        runtime.close()  # Release is verified before acknowledging disconnect.
                        runtime.event('operator_end_session')
                        self.send(200,{'status':'closing','device_cleanup_confirmed':True})
                        threading.Thread(target=self.server.shutdown,daemon=True).start()
                        return
                if route=='/api/hardware/cap/start' and body.get('task') in ('probe','pick-place'):
                    if set(body)!={'model_mode','task','authorization','probe_distance_m','confirmed'} or body['confirmed'] is not True:
                        raise ValueError('explicit_physical_task_authorization_required')
                    if runtime.adapter.synthetic or body['model_mode']=='fixture':raise ValueError('physical_task_requires_live_adapter_and_real_model')
                    from robol2l_deploy.cap.physical_task import PhysicalProbeTask, PhysicalPickPlaceTask
                    task=PhysicalProbeTask(body['probe_distance_m']) if body['task']=='probe' else PhysicalPickPlaceTask()
                    model=make_model(body['model_mode'])
                    return self.send(202,run_cap(model,task,authorization=body['authorization'],
                        probe_distance_m=body['probe_distance_m'] if body['task']=='probe' else .004))
                if route=='/api/hardware/cap/start' and set(body) in ({'model_mode'},{'model_mode','task'}):
                    from robol2l_deploy.cap.model import FeedbackFixture, ConfiguredModel
                    from robol2l_deploy.cap.tasks import MockReachTask, VisualPreparationTask
                    task_name=body.get('task','mock')
                    if task_name not in ('mock','visual'):raise ValueError('unknown_cap_task')
                    if task_name=='visual' and (body['model_mode']=='fixture' or runtime.adapter.synthetic):
                        raise ValueError('visual_preparation_requires_real_model_and_physical_observation')
                    model=make_model(body['model_mode'])
                    return self.send(202,run_cap(model,VisualPreparationTask() if task_name=='visual' else MockReachTask()))
                if route=='/api/hardware/cap/continue' and set(body)=={'session','model_mode','message'}:
                    from robol2l_deploy.cap.continuation import task_from_state
                    previous=cap.stored_session(body['session'])
                    if previous['synthetic']!=runtime.adapter.synthetic:raise ValueError('cap_task_mismatch')
                    if not isinstance(body['message'],str):raise ValueError('invalid_operator_message')
                    task=task_from_state(previous)
                    physical=not runtime.adapter.synthetic and not getattr(task,'read_only',False)
                    if not runtime.adapter.synthetic and body['model_mode']=='fixture':raise ValueError('physical_task_requires_live_adapter_and_real_model')
                    return self.send(202,run_cap(make_model(body['model_mode']),task,
                        authorization='Human clicked Continue current task in the panel' if physical else None,
                        probe_distance_m=task.context.metadata.get('distance_m',.004),
                        continuation=body['session'],message=body['message']))
                if route=='/api/hardware/cap/pause' and body=={}:
                    cap.pause();return self.send(200,cap.snapshot())
                if route=='/api/hardware/cap/prepare' and body=={}:
                    from robol2l_deploy.cap.tasks import prepare_pick_place
                    from robol2l_deploy.cap.storage import write_json
                    prepared=prepare_pick_place()
                    write_json(runtime.directory/'prepared-pick-place.json',prepared)
                    return self.send(200,prepared)
                if route=='/api/hardware/jobs' and set(body)=={'request_id','operation','arguments'}:
                    with control_lock:
                        operator.idle()
                        return self.send(202,runtime.submit(**body))
                if route=='/api/hardware/pause' and set(body)=={'paused'} and type(body['paused']) is bool:
                    runtime.pause(body['paused']);return self.send(200,runtime.snapshot())
                if route=='/api/hardware/initial-position/capture' and body=={'confirmed':True}:
                    if experiment.active():raise ValueError('end_experiment_before_setting_initial_position')
                    operator.idle()
                    return self.send(200,runtime.capture_initial_position(confirmed=True))
                if route=='/api/hardware/desk-credentials':
                    with control_lock:
                        if experiment.busy(): raise ValueError('experiment_busy')
                        operator.idle()
                        from robol2l_deploy.platforms.franka.adapters.desk import validate_credentials
                        credentials=validate_credentials(body)
                        with runtime.lease():
                            changed = (os.environ.get('FRANKA_DESK_USERNAME') != credentials['username'] or
                                       os.environ.get('FRANKA_DESK_PASSWORD') != credentials['password'])
                            if not changed:
                                return self.send(200, {'configured':True})
                            if hasattr(runtime.adapter, 'release_desk_control'):
                                released=runtime.adapter.release_desk_control()
                                if not released['ok']: raise ValueError('desk_control_release_failed')
                            os.environ['FRANKA_DESK_USERNAME']=credentials['username']
                            os.environ['FRANKA_DESK_PASSWORD']=credentials['password']
                            runtime.event('desk_credentials_updated', configured=True)
                        return self.send(200, {'configured':True})
                if route=='/api/hardware/desk-operation' and isinstance(body,dict) and {'action'} <= set(body) <= {'action','confirmed','recovery_view_id'}:
                    with control_lock:
                        if experiment.desk_busy() and not review_read: raise ValueError('experiment_busy')
                        operator.idle()
                        receipt = runtime.desk_operation(**body)
                        if body['action'] != 'status': experiment.record_desk_action(body['action'], receipt)
                        return self.send(200,public(receipt))
                if route=='/api/hardware/desk-control/release' and body=={}:
                    with control_lock:
                        if experiment.desk_busy(): raise ValueError('experiment_busy')
                        operator.idle()
                        receipt=runtime.release_desk_control()
                        experiment.record_desk_action('release', dict(receipt, operation='release'))
                        return self.send(200,public(receipt))
                if route=='/api/hardware/unlock':
                    with control_lock:
                        if experiment.desk_busy(): raise ValueError('experiment_busy')
                        operator.idle()
                        if set(body) != {'confirmed'} or body['confirmed'] is not True:
                            raise ValueError('joint_unlock_safety_confirmation_required')
                        receipt=runtime.unlock(confirmed=True);experiment.record_unlock(receipt)
                        return self.send(200,public(receipt))
                if route=='/api/hardware/localize' and set(body)=={'observation_id','camera_name','pixel'}:
                    runtime.event('operator_pixel_measurement',**body,autonomy_evidence=False)
                    return self.send(200,public(runtime.localize_pixel(**body)))
                if route=='/api/hardware/measure' and set(body)=={'observation_id','camera_name','box'}:
                    runtime.event('operator_region_measurement',**body,autonomy_evidence=False)
                    return self.send(200,public(runtime.measure_region(**body)))
                raise ValueError('invalid_request')
            except Exception as error:
                from robol2l_deploy.localization import chinese_error
                return self.send(409,{'error':str(error),'message_zh':chinese_error(error)})
            finally:
                desk_caller.page=None
                control_lock.release()
    from studio.native_ui import native_surface
    return native_surface(Handler,experiment.directory)
