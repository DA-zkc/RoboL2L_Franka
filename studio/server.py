"""Loopback read-only Franka Studio. Never imports an adapter, owns a Desk page or sends a command."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
import argparse, hashlib, json, mimetypes, re, time

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'studio/static'
def static_file(path):
    # Resolve public assets on each request so a frontend update needs no Runtime restart.
    if path == '/':
        return STATIC / 'index.html'
    if not re.fullmatch(r'/(?:[A-Za-z0-9_-]+\.(?:css|m?js)|assets/[A-Za-z0-9_-]+\.(?:svg|woff2|txt))', path):
        return None
    candidate = (STATIC / path[1:]).resolve()
    return candidate if candidate.is_relative_to(STATIC) and candidate.is_file() else None

def read(path, port=8771):
    c = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        c.request('GET','/api/hardware/'+path,headers={'X-Status-Poll':'1'})
        r=c.getresponse()
        if r.status != 200:
            detail=r.read(8192)
            if any(x in detail for x in (b'status_sample_busy', b'station_busy')): raise BlockingIOError()
            raise OSError('read unavailable')
        return r.read(), r.getheader('Content-Type','application/json'), r.getheader('X-Runtime-Id')
    finally: c.close()

def pick(d,*keys):
    return {k:d[k] for k in keys if k in d}

def record_view(d):
    # Index/trace includes all calls. Heavy per-call payloads are loaded on demand.
    value=pick(d,'session_id','status','goal','criteria','reason','outcome','completion_report','physical_task_success','model','reference_material','operator_summary','steps','interventions','record_cameras','speed_factor','reset_speed_factor','error_category','model_failure','assistance_request','attempts','synthetic','tags','initial','initial_position','events','model_failures','replays')
    value['view_schema']=2
    value['versions']=[]
    for v in d.get('versions',[]):
        ver=pick(v,'version','status','outcome','reason','post','videos','replays','failure','completion_report','counted','before','after','motion')
        ver['programs']=[]
        for p in v.get('programs') or [v]:
            item=pick(p,'program_id','source','source_sha256','reason','status','outcome','pre_a','pre_b','post','rejected','videos','motion','before','after','counted','player_pre','player_post')
            fb=p.get('feedback') or {};item.update(feedback=pick(fb,'result','error','stdout'),error=fb.get('error'), calls=[pick(x,'id','tool','line','ok','started_s') for x in fb.get('calls',[])])
            ver['programs'].append(item)
        value['versions'].append(ver)
    return value

def calibration():
    cfg=json.loads((ROOT/'config/reference/station.json').read_text())
    prov=json.loads((ROOT/'config/reference/calibration-provenance.json').read_text()); result=[]
    for role in ('global','wrist'):
        name=cfg[role+'_calibration']; record=prov.get(name,{})
        actual=hashlib.sha256((ROOT/'config/reference'/name).read_bytes()).hexdigest()
        result.append(dict(role=role,serial=cfg[role+'_serial'],file=name,sha256=actual,
            matches=actual==cfg.get(role+'_calibration_sha256', record.get('sha256')),
            status=record.get('status'), thresholds=record.get('accepted_thresholds')))
    return result

def stream_archive(handler, rid):
    # The Runtime builds the ZIP on disk. Forward it in chunks to bound memory on both servers.
    import shutil
    conn = HTTPConnection('127.0.0.1',getattr(handler,'runtime_read_port',8771),timeout=300)
    try:
        conn.request('GET','/api/hardware/experiment/export?id='+rid)
        response=conn.getresponse()
        if response.status!=200 or response.getheader('Content-Type')!='application/zip':
            return handler.reply(response.status if response.status>=400 else 502,{'error':'archive_unavailable'})
        handler.send_response(200)
        handler.send_header('Content-Type','application/zip')
        handler.send_header('Content-Length',str(int(response.getheader('Content-Length'))))
        handler.send_header('Content-Disposition','attachment; filename="'+rid+'.zip"')
        handler.send_header('Cache-Control','no-store')
        handler.send_header('X-Content-Type-Options','nosniff')
        handler.end_headers()
        try:shutil.copyfileobj(response,handler.wfile,256*1024)
        except (BrokenPipeError,ConnectionResetError):pass
    finally:conn.close()

def forward_playback(handler,rid,name):
    """Forward a browser range read to the existing Runtime on this workstation."""
    import shutil
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,96}',rid) or not re.fullmatch(r'camera-[A-Za-z0-9_-]+\.mp4',name):
        raise ValueError()
    conn=HTTPConnection('127.0.0.1',8771,timeout=620)
    try:
        headers={'Range':handler.headers['Range']} if handler.headers.get('Range') else {}
        conn.request('GET','/api/playback?'+urlencode(dict(id=rid,file=name)),headers=headers)
        response=conn.getresponse()
        if response.status not in (200,206) or response.getheader('Content-Type')!='video/mp4':
            return handler.reply(response.status if response.status>=400 else 502,{'error':'playback_unavailable'})
        handler.send_response(response.status)
        for k in ('Content-Type','Content-Length','Content-Range','Accept-Ranges','Cache-Control'):
            if response.getheader(k):handler.send_header(k,response.getheader(k))
        handler.end_headers()
        try:shutil.copyfileobj(response,handler.wfile,262144)
        except (BrokenPipeError,ConnectionResetError):pass
    finally:conn.close()

class Handler(BaseHTTPRequestHandler):
    def reply(self, code, data, mime='application/json', name=None):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        frame_sources = "frame-src http://127.0.0.1:8765 http://127.0.0.1:8767; " if getattr(self,"runtime_read_port", None) else "frame-src 'none'; "
        self.send_header('Content-Security-Policy',frame_sources+"default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; img-src 'self' blob:; connect-src 'self'; style-src 'self'; script-src 'self'")
        if name:self.send_header('Content-Disposition','attachment; filename="'+name+'"')
        self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def denied(self): return self.reply(405,{'error':'preview_read_only'})
    do_POST=do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_TRACE=do_CONNECT=denied
    def do_GET(self):
        if self.headers.get('Host') not in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}:return self.reply(403,{'error':'host_rejected'})
        uri=urlsplit(self.path);p=uri.path; q=parse_qs(uri.query)
        f=static_file(p)
        if f:
            kind = 'text/javascript' if f.suffix in {'.js', '.mjs'} else mimetypes.guess_type(f.name)[0]
            return self.reply(200, f.read_bytes(), kind or 'application/octet-stream')
        def fetch(path):
            if getattr(self.server, 'demo', False):
                try: from studio.demo import read as example
                except ImportError: from demo import read as example
                return example(path)
            return read(path, getattr(self, "runtime_read_port", 8771))
        def get(path): data,_,owner=fetch(path);return json.loads(data),owner
        try:
            if p=='/api/status':
                with ThreadPoolExecutor(max_workers=2) as pool:
                    now=pool.submit(get,'state');exp=pool.submit(get,'experiment/state');s,owner=now.result();e,eo=exp.result()
                if not owner or owner!=eo:raise OSError()
                cap=s.get('capabilities') or {}
                if cap.get('embodiment') != 'franka_fr3' or cap.get('arms') != ['primary'] or type(cap.get('synthetic')) is not bool:
                    return self.reply(409,{'error':'franka_identity_unverified'})
                conn=s.get('connection') or {}; dev=conn.get('robot_state') or {}
                raw=(conn.get('error_details') or {}).get('details') or {}
                raw=raw.get('robot_state') or {}
                if isinstance(raw.get('timestamp_s'),(float,int)) and 0<=time.time()-raw['timestamp_s']<10:
                    dev={'robot_mode':raw.get('mode_name'),'has_errors':raw.get('has_errors')}
                elif dev and conn.get('status') in ('state_read','observation_read') and 0<=time.time()-(conn.get('checked_at_s') or 0)<10:
                    dev={'robot_mode':'idle','has_errors':False}
                else:dev={}
                e=pick(e,'session_id','status','goal','criteria','attempts','reason','steps','events','busy','assistance_request','model_failure','error_category','reference_material','model','initial_position_config','next_experiment_initial_position','initialization_retry_count','initialization_retry_available','review_retry_supported','model_retry_supported','maximum_attempts','model_failure_blocks_reset','gate','speed_factor','reset_speed_factor','physical_task_success','active_replay_version','active_replay_id','recording_channels','idle_reset_supported','bound_start_supported','review_token')
                return self.reply(200,dict(owner=owner,sampled=time.time(),experiment=e,capabilities=pick(cap,'busy','paused','faulted','motion_enabled','synthetic','cameras','robot_backend'),connection=pick(conn,'status','checked_at_s','cameras'),device=pick(dev,'robot_mode','has_errors','robot_errors','controller_errors','errors','timestamp_s'),hand_busy=s.get('hand_busy'),generation=s.get('job_generation')))
            if p=='/api/calibration':return self.reply(200,calibration())
            if p=='/api/activity':
                d,o=get('agent-activity');return self.reply(200,dict(owner=o,activity=d))
            if p=='/api/setup':
                d,o=get('experiment/settings');skills,so=get('experiment/skills');tasks,to=get('experiment/presets')
                if not o or o!=so or o!=to:raise OSError()
                return self.reply(200,dict(owner=o,mode=d.get('mode'),codex_model=d.get('codex_model'),profile=d.get('profile_id'),
                    profiles={k:pick(v,'name','model','provider') for k,v in d.get('profiles',{}).items()},
                    active=skills.get('active'),libraries=[pick(x,'name','file_count') for x in skills.get('libraries',[])],tasks=tasks.get('presets',[])))
            if p=='/api/history':
                d,_=get('experiment/records');return self.reply(200,[pick(r,'session_id','goal','status','attempts','updated_s','tags','outcome','record_summary','operator_summary') for r in d.get('records',[])])
            if p=='/api/frame':
                camera=q.get('camera',[''])[0];channel=q.get('channel',[''])[0]
                if camera not in ('global','wrist') or channel not in ('rgb','depth'):raise ValueError()
                data,mime,_=fetch('stream?'+urlencode(dict(camera=camera,depth=int(channel=='depth'),single=1)))
                return self.reply(200,data,mime)
            root=getattr(self,'studio_record_root',None) or getattr(self.server,'studio_record_root',None)
            if p=='/api/playback' and not root and not getattr(self.server,'demo',False) and not getattr(self,'runtime_read_port',None):
                return forward_playback(self,q.get('id',[''])[0],q.get('file',[''])[0])
            if p=='/api/playback' and root:
                from studio.playback import playback_file,serve
                path=playback_file(root,q.get('id',[''])[0],q.get('file',[''])[0])
                return serve(self,path)
            if p in ('/api/requests','/api/request','/api/initial-image'):
                rid=q.get('id',[''])[0];file=q.get('file',[''])[0]
                if not re.fullmatch('[a-zA-Z0-9_-]{1,96}',rid):raise ValueError()
                if root:
                    from studio.evidence import evidence
                    data,mime=evidence(root,rid,p[5:],file)
                    return self.reply(200,data,mime)
                data,mime,_=fetch('experiment'+p[4:]+'?'+urlencode(dict(id=rid,file=file)))
                return self.reply(200,data,mime)
            if p in ('/api/record','/api/export','/api/receipt','/api/video'):
                rid=q.get('id',[''])[0]
                if not re.fullmatch('[a-zA-Z0-9_-]{1,96}',rid):raise ValueError()
                if p=='/api/export':
                    if not getattr(self.server,'demo',False):
                        return stream_archive(self,rid)
                    data,mime,_=fetch('experiment/export?id='+rid);return self.reply(200,data,mime,rid+'.zip')
                if p=='/api/video':
                    name=q.get('file',[''])[0]
                    if not re.fullmatch(r'[a-zA-Z0-9_.-]+\.mp4',name):raise ValueError()
                    data,mime,_=fetch('experiment/video?'+urlencode(dict(session=rid,file=name)));return self.reply(200,data,mime)
                d,_=get('experiment/record?id='+rid)
                if d.get('session_id')!=rid:raise OSError()
                if p=='/api/record':return self.reply(200,record_view(d))
                for v in d.get('versions',[]):
                    for prog in v.get('programs') or [v]:
                        if [v.get('version'),prog.get('program_id')]!=[q.get('version',[''])[0],q.get('program',[''])[0]]:continue
                        for x in (prog.get('feedback') or {}).get('calls',[]):
                            if x.get('id')==q.get('call',[''])[0]:return self.reply(200,x)
                raise ValueError()
            return self.reply(404,{'error':'unknown_read'})
        except BlockingIOError:return self.reply(409,{'error':'busy'})
        except (ValueError,KeyError):return self.reply(400,{'error':'invalid_read'})
        except Exception:return self.reply(503,{'error':'read_unavailable'})
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8784);parser.add_argument('--record-root',type=Path,help='local experiment directory for archived evidence and browser playback');parser.add_argument('--demo',action='store_true',help='serve software fixtures without any upstream connection');args=parser.parse_args()
    if args.port in (8770,8771,8772,8773,8782,8783):parser.error('reserved workstation port')
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);server.demo=args.demo;server.studio_record_root=args.record_root;server.serve_forever()
