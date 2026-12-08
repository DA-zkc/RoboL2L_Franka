"""Loopback-only calibration UI. Robot access is strictly read-only."""
from uuid import uuid4
import argparse, io, json, hashlib, subprocess, tempfile, threading, time, zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import cv2
import numpy as np
from fr3_agent.board import detect_charuco
from fr3_agent.geometry import transform

ROOT=Path(__file__).resolve().parents[1]
def read(p):return json.loads(Path(p).read_text())
def save(p,d):
 p=Path(p);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(d,indent=2,allow_nan=False));tmp.replace(p)
def angle(a,b):return float(np.linalg.norm(cv2.Rodrigues(a[:3,:3].T@b[:3,:3])[0])*180/np.pi)
def rms(e):return float(np.sqrt(np.mean(np.sum(e*e,axis=1))))
def project(t,obj,k):
 obj=np.asarray(obj,float);t=transform(t)
 if np.any((obj@t[:3,:3].T+t[:3,3])[:,2]<=0):raise ValueError('标定板位于相机后方')
 K=np.array([[k['fx'],0,k['ppx']],[0,k['fy'],k['ppy']],[0,0,1.]])
 return cv2.projectPoints(obj,cv2.Rodrigues(t[:3,:3])[0],t[:3,3],K,np.array(k['coeffs']))[0].reshape(-1,2)
def analyze(raw,meta,board):
 k=meta['intrinsics']
 if k.get('distortion_model_enum') not in [0,3,4]:raise ValueError('不支持的畸变模型')
 im=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
 if im is None:raise ValueError('图像解码失败')
 K=np.array([[k['fx'],0,k['ppx']],[0,k['fy'],k['ppy']],[0,0,1.]])
 obj,img,ids=detect_charuco(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),board,K,np.array(k['coeffs']))
 ok,rv,tv=cv2.solvePnP(obj,img,K,np.array(k['coeffs']))
 if not ok or tv[2,0]<=0:raise ValueError('无法求解标定板位姿')
 B=np.eye(4);B[:3,:3]=cv2.Rodrigues(rv)[0];B[:3,3]=tv.ravel();obj=obj.reshape(-1,3);img=img.reshape(-1,2)
 err=rms(project(B,obj,k)-img)
 cv2.aruco.drawDetectedCornersCharuco(im,img.reshape(-1,1,2),np.array(ids['corner_ids']).reshape(-1,1));cv2.drawFrameAxes(im,K,np.array(k['coeffs']),rv,tv,.04)
 row=dict(B=B.tolist(),obj=obj.tolist(),img=img.tolist(),k=k,single_rms_px=err,corners=len(obj),tilt_deg=float(np.degrees(np.arccos(np.clip(abs(B[2,2]),0,1)))))
 return row,cv2.imencode('.jpg',im)[1].tobytes()
def diversity(rows):
 if len(rows)<3:return [0.,0.,0.]
 base=np.array(rows[0]['A'])[:3,:3]
 return np.linalg.svd([cv2.Rodrigues(base.T@np.array(r['A'])[:3,:3])[0].ravel() for r in rows[1:]],compute_uv=False).tolist()
def duplicate(A,rows):
 return any(np.linalg.norm(A[:3,3]-np.array(r['A'])[:3,3])<.01 and angle(A,np.array(r['A']))<5 for r in rows)
def stationary(states):
 ref=states[0]
 for s in states:
  transform(s['T_base_ee']);transform(s['F_T_EE'])
  if s['has_errors'] or np.max(np.abs(s['dq']))>.005:raise ValueError('机械臂正在运动或有报警')
  if np.max(np.abs(np.array(s['q'])-ref['q']))>.002:raise ValueError('采样期间机械臂发生移动')
  if not np.allclose(s['F_T_EE'],ref['F_T_EE'],atol=1e-7):raise ValueError('EE 配置改变，请新建标定')

class App:
 def __init__(self,hardware=True):
  self.state_key=uuid4().hex;self.draft=None;self.lock=threading.RLock();self.robot_lock=threading.Lock();self.closed=False;self.busy=False;self.message='请新建标定会话';self.camera='启动中';self.robot='连接中';self.still=False;self.preview=None;self.quality={};self.proc=None;self.job=None;self.session=None;self.folder=None;self.temp=tempfile.TemporaryDirectory(prefix='435le-panel-');self.stream=Path(self.temp.name);self.hardware=hardware
  if hardware:
   self.proc=subprocess.Popen([str(ROOT/'native/build/gemini_stream'),str(self.stream)],stdout=subprocess.DEVNULL)
   threading.Thread(target=self.preview_loop,daemon=True).start();threading.Thread(target=self.robot_loop,daemon=True).start()
  else:self.camera='测试模式，无相机';self.robot='测试模式，无机器人'
 def state(self):
  if not self.hardware:raise ValueError('测试模式禁止真机采集')
  with self.robot_lock:
   p=subprocess.run([str(ROOT/'native/build/fr3_readonly'),'172.16.0.2','state'],capture_output=True,text=True,timeout=8)
  if p.returncode:raise ValueError('FCI 不可用：Desk 顶栏 172.16.0.2 / N/A → Activate FCI。'+p.stderr.strip())
  return json.loads(p.stdout)
 def frame(self,after=None):
  m=read(self.stream/'latest.json')
  age=time.monotonic()-m['host_monotonic_s']
  if age<0 or age>.5 or (after is not None and m['host_monotonic_s']<=after):raise ValueError('等待相机新帧')
  return (self.stream/m['file']).read_bytes(),m
 def preview_loop(self):
  while not self.closed:
   try:
    if self.proc.poll() is not None:raise ValueError('相机进程已退出，请关闭其他预览后重启面板')
    raw,m=self.frame();board=read(ROOT/'config/board.json')
    try:r,jpg=analyze(raw,m,board);q={'corners':r['corners'],'rms':r['single_rms_px']}
    except Exception as e:jpg=raw;q={'error':'未检测到足够的清晰角点，请让标定板进入画面并调整倾角'}
    with self.lock:self.preview=jpg;self.quality=q;self.camera='已连接'
   except Exception as e:
    with self.lock:self.camera=('等待相机启动或新画面' if isinstance(e,FileNotFoundError) else str(e));self.preview=None
   time.sleep(.15)
 def robot_loop(self):
  while not self.closed:
   if not self.busy:
    try:
     s=self.state();stationary([s]);self.robot='已连接';self.still=True
    except Exception as e:self.robot=str(e);self.still=False
   time.sleep(1)
 def persist(self):save(self.folder/'session.json',self.session)
 def new(self):
  self.draft=None
  stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ');self.folder=ROOT/'runs'/('435le-panel-'+stamp);self.folder.mkdir()
  self.session={'id':self.folder.name,'board_config':read(ROOT/'config/board.json'),'samples':[],'heldout_samples':[],'rows':[],'status':'collecting','candidate':None,'motion_sent':False,'uses_wrist_handeye':False};self.persist();self.message='新会话已创建，保持相机、基座和贴板固定'
 def invalidate(self):
  self.draft=None;self.session.update(candidate=None,candidate_sha256=None,status='collecting',heldout_samples=[])
 def stage_result(self,c):
  # Ephemeral until the operator explicitly saves. Bind the click to this solve and session.
  from uuid import uuid4
  self.draft=(self.folder,uuid4().hex,c)
  self.message='Solve complete. Inspect the fit error, then save the calibration result before collecting independent checks.'
 def current_draft(self):
  return self.draft if self.draft and self.draft[0]==self.folder else None
 def save_result(self,data):
  d=self.current_draft()
  if not d or data.get('session')!=self.session.get('id') or data.get('draft')!=d[1]:
   raise ValueError('This solve is no longer current. Inspect the current session before saving.')
  name='candidate-'+d[1]+'.json';save(self.folder/name,d[2])
  self.session.update(candidate=name,candidate_sha256=hashlib.sha256((self.folder/name).read_bytes()).hexdigest(),status='candidate_ready')
  self.persist();self.draft=None;self.message='Candidate saved to this session. Capture three independent checks. The station baseline is unchanged.'
 def capture(self,role):
  if not self.session:raise ValueError('请先新建标定')
  if role not in ['fit','heldout']:raise ValueError('采样类型错误')
  if role=='heldout' and not self.session['candidate']:raise ValueError('请先完成求解')
  states=[];start=time.monotonic()
  while time.monotonic()-start<1.0:
   states.append(self.state());stationary(states);time.sleep(.15)
  states.append(self.state());boundary=time.monotonic();deadline=boundary+3
  while True:
   try:raw,meta=self.frame(boundary);break
   except (ValueError,FileNotFoundError):
    if time.monotonic()>deadline:raise ValueError('未取得新鲜相机图像，采样取消')
    time.sleep(.05)
  states.append(self.state());stationary(states)
  session=self.session
  if session.get('F_T_EE') is not None and not np.allclose(states[-1]['F_T_EE'],session['F_T_EE'],atol=1e-7):raise ValueError('EE 配置与本会话不同，请新建会话')
  if session.get('intrinsics') is not None and (meta['intrinsics']!=session['intrinsics'] or meta['camera_serial']!=session['camera_serial']):raise ValueError('设备或内参变化，请新建会话')
  row,jpg=analyze(raw,meta,session['board_config'])
  if row['single_rms_px']>1:raise ValueError('图像拟合 RMS 超过 1 px，请调整视角')
  A=transform(states[-1]['T_base_ee'])
  if duplicate(A,session['rows']):raise ValueError('姿态重复：请移动至少 10 mm 或转动至少 5°')
  index=max([r['index'] for r in session['rows']]+[int(p.name.split('-')[-1]) for p in self.folder.glob('sample-*') if p.is_dir()]+[0])+1;p=self.folder/f'sample-{index:03d}';p.mkdir();(p/'rgb.jpg').write_bytes(raw);(p/'overlay.jpg').write_bytes(jpg);save(p/'observation.json',meta);save(p/'robot_states.json',states)
  row.update(A=A.tolist(),index=index,role=role,excluded=False,path=str(p),frame_id=meta['frame_id'],opencv_projection=project(np.array(row['B']),row['obj'],row['k']).tolist())
  if role=='heldout':
   cp=self.folder/session['candidate'];c=read(cp)
   if hashlib.sha256(cp.read_bytes()).hexdigest()!=session['candidate_sha256']:raise ValueError('候选参数文件发生变化')
   pred=np.linalg.inv(np.array(c['T_base_Gemini_color']))@A@np.array(c['T_EE_board']);B=np.array(row['B'])
   v={'prediction_rms_px':rms(project(pred,row['obj'],row['k'])-row['img']),'board_origin_difference_mm':float(np.linalg.norm(pred[:3,3]-B[:3,3])*1000),'board_rotation_difference_deg':angle(pred,B),'candidate_sha256':session['candidate_sha256']}
   v['passed']=v['prediction_rms_px']<=2 and v['board_origin_difference_mm']<=3 and v['board_rotation_difference_deg']<=1;row['validation']=v;session['heldout_samples'].append(index)
  else:self.invalidate()
  session.update(F_T_EE=states[-1]['F_T_EE'],intrinsics=meta['intrinsics'],camera_serial=meta['camera_serial']);session['rows'].append(row)
  session['samples']=[r['path'] for r in session['rows'] if r['role']=='fit' and not r['excluded']]
  if role=='heldout':
   vals=[r['validation'] for r in session['rows'] if r['index'] in session['heldout_samples']];session['status']='consistency_passed' if len(vals)>=3 and all(v['passed'] for v in vals) else 'validation_pending_or_failed'
  save(p/'sample.json',row);self.persist();self.message=f'已保存第 {index} 组，'+('独立验证' if role=='heldout' else '拟合样本')
 def fit(self):
  if not self.session:raise ValueError('请先新建标定')
  rows=[r for r in self.session['rows'] if r['role']=='fit' and not r['excluded']]
  if len(rows)<12:raise ValueError('至少需要 12 个有效拟合姿态')
  if diversity(rows)[1]<.15:raise ValueError('绕两个独立轴的旋转覆盖不足')
  self.invalidate();self.persist();As=[np.linalg.inv(np.array(r['A'])) for r in rows];Bs=[np.array(r['B']) for r in rows]
  rot,t=cv2.calibrateHandEye([a[:3,:3] for a in As],[a[:3,3] for a in As],[b[:3,:3] for b in Bs],[b[:3,3] for b in Bs],method=cv2.CALIB_HAND_EYE_PARK);G=np.eye(4);G[:3,:3]=rot;G[:3,3]=t.ravel();transform(G)
  with tempfile.TemporaryDirectory(dir=self.temp.name) as scratch:
   work=Path(scratch);save(work/'session.json',self.session)
   save(work/f'corners-{len(rows)}.json',{'board_config':self.session['board_config'],'rows':rows,'initial_G':G.tolist()})
   solver=ROOT/'.venv-collision/bin/python';self.job=subprocess.Popen([str(solver),str(ROOT/'tools/solve_435le_session.py'),str(work)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
   with (self.folder/'solver.log').open('w') as log:
    for line in self.job.stdout:
     if not line.startswith('FIT '):log.write(line);log.flush()
     if line.startswith('PROGRESS'):self.message='留一验证 '+line.strip().replace('PROGRESS','')
   code=self.job.wait();self.job.stdout.close()
   if code:raise ValueError('求解失败，详情见 solver.log')
   name=f'joint-fit-{len(rows)}.candidate.json';c=read(work/name)
  if not c['success'] or not all(x['fit_success'] for x in c['leave_one_out']):raise ValueError('优化或留一验证失败')
  transform(c['T_base_Gemini_color']);transform(c['T_EE_board'])
  c.update(camera_serial=self.session['camera_serial'],F_T_EE=self.session['F_T_EE'],camera_frame='color_optical',parent_frame='base',units='meters',status='candidate_not_deployed')
  self.stage_result(c)
 def launch_current(self,action,data):
  with self.lock:
   if self.busy:raise ValueError('Station busy. Wait for the current operation.')
   if not isinstance(data,dict) or data.get('state_key')!=self.state_key:raise ValueError('The calibration session changed. Review the current samples and try again.')
   self.state_key=uuid4().hex
   self.launch(action,data)
 def launch(self,action,data):
  with self.lock:
   if self.busy:raise ValueError('操作进行中，请勿重复点击')
   self.busy=True;self.message='处理中：'+{'capture':'等待静止并采集新帧','fit':'初始化求解','new':'创建会话','exclude':'更新样本'}.get(action,action)
  def work():
   try:
    from calibration_lock import calibration_or_return
    with calibration_or_return():
     if action=='new':self.new()
     elif action=='capture':self.capture(data.get('role','fit'))
     elif action=='fit':self.fit()
     elif action=='save':self.save_result(data)
     elif action=='reconnect':
      if not self.hardware:raise ValueError('测试模式无相机')
      if self.proc and self.proc.poll() is None:
       self.proc.terminate()
       try:self.proc.wait(timeout=5)
       except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
      self.stream=Path(self.temp.name)/str(time.time_ns());self.stream.mkdir();self.proc=subprocess.Popen([str(ROOT/'native/build/gemini_stream'),str(self.stream)],stdout=subprocess.DEVNULL);self.message='正在重新连接相机'
     elif action=='exclude':
      if not self.session:raise ValueError('没有会话')
      row=next(r for r in self.session['rows'] if r['index']==int(data['index']) and r['role']=='fit');row['excluded']=not row['excluded'];self.invalidate();self.session['samples']=[r['path'] for r in self.session['rows'] if r['role']=='fit' and not r['excluded']];self.persist();self.message='样本已更新，原求解和验证已过期'
     else:raise ValueError('未知操作')
   except Exception as e:self.message='操作未完成：'+str(e)
   finally:self.busy=False
  threading.Thread(target=work,daemon=True).start()
 def status(self):
  with self.lock:
   s=self.session;rows=[] if not s else s['rows'];fits=[r for r in rows if r['role']=='fit' and not r['excluded']]
   d=self.current_draft()
   return {'state_key':self.state_key,'explicit_save':True,'draft_id':d[1] if d else None,'camera':self.camera,'robot':self.robot,'still':self.still,'quality':self.quality,'busy':self.busy,'message':self.message,'session':None if not s else {'id':s['id'],'status':s['status'],'candidate':s['candidate'],'candidate_sha256':s.get('candidate_sha256'),'fit_count':len(fits),'heldout_count':len(s['heldout_samples']),'diversity':diversity(fits),'rows':[{k:r.get(k) for k in ['index','role','excluded','corners','single_rms_px','validation']} | {'validation_current':r['index'] in s['heldout_samples']} for r in rows]},'result':d[2] if d else read(self.folder/s['candidate']) if s and s['candidate'] else None}
 def close(self):
  self.closed=True
  for p in [self.proc,self.job]:
   if p and p.poll() is None:
    p.terminate()
    try:p.wait(timeout=5)
    except subprocess.TimeoutExpired:p.kill();p.wait()
  self.temp.cleanup()

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def send(self,data,mime='application/json',code=200):
  if isinstance(data,dict):data=json.dumps(data,allow_nan=False).encode()
  self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(data)
 def do_GET(self):
  try:
   path=self.path.split('?')[0]
   if path=='/api/status':return self.send(self.server.app.status())
   if path=='/api/candidate':
    from urllib.parse import urlsplit,parse_qs
    q=parse_qs(urlsplit(self.path).query);app=self.server.app
    with app.lock:
     s=app.session
     if app.busy or not s or not s.get('candidate') or q.get('session')!=[s['id']] or q.get('sha256')!=[s['candidate_sha256']]:return self.send({'error':'Current candidate required.'},code=409)
     raw=(app.folder/s['candidate']).read_bytes()
     if hashlib.sha256(raw).hexdigest()!=s['candidate_sha256']:return self.send({'error':'Candidate digest changed.'},code=409)
    return self.send(raw)
   if path=='/frame.jpg':
    raw=self.server.app.preview
    return self.send(raw or b'', 'image/jpeg',200 if raw else 503)
   if path=='/api/export':
    app=self.server.app
    if not app.folder or app.busy:return self.send({'error':'没有可导出的空闲会话'},code=409)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
     for f in app.folder.rglob('*'):
      if f.is_file():z.write(f,str(f.relative_to(app.folder)))
    return self.send(buf.getvalue(),'application/zip')
   if path.startswith('/sample/'):
    index=int(path.split('/')[-1]);return self.send((self.server.app.folder/f'sample-{index:03d}/overlay.jpg').read_bytes(),'image/jpeg')
   files={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
   if path not in files:return self.send({'error':'Not found'},code=404)
   mime={'/':'text/html; charset=utf-8','/app.js':'text/javascript; charset=utf-8','/style.css':'text/css'}[path];self.send((ROOT/'calibration_ui'/files[path]).read_bytes(),mime)
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception as e:self.send({'error':str(e)},code=400)
 def do_POST(self):
  try:
   origin=self.headers.get('Origin');host=self.headers.get('Host')
   if host not in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'] or (origin and origin not in [f'http://{host}']):return self.send({'error':'Only local same-origin requests allowed'},code=403)
   length=int(self.headers.get('Content-Length','0'))
   if length>4096:raise ValueError('请求过大')
   data=json.loads(self.rfile.read(length) or b'{}');action=self.path.removeprefix('/api/')
   if action not in ['new','capture','fit','save','exclude','reconnect']:raise ValueError('未知操作')
   self.server.app.launch_current(action,data);self.send({'accepted':True},code=202)
  except Exception as e:self.send({'error':str(e)},code=409)

def main():
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8765);p.add_argument('--no-hardware',action='store_true');args=p.parse_args();server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);app=App(not args.no_hardware);server.app=app
 print(f'435Le 标定面板：http://127.0.0.1:{args.port}  （Ctrl+C 退出）',flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close();app.close()
if __name__=='__main__':main()
