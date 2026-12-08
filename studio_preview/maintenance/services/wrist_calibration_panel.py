"""Local eye-in-hand panel. Uses only read-only Franka state and wrist RGB."""
import argparse
import copy
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from http.server import ThreadingHTTPServer
import cv2
import numpy as np
import calibration_panel as shared

ROOT = Path(__file__).resolve().parents[1]
SERIAL = '261822078629'
IMPORT_SOURCE = ROOT/'runs/handeye-check-20261115-session01'
REFERENCE = ROOT/'config/handeye.json'
if not REFERENCE.exists():
    REFERENCE = ROOT/'runs/handeye-20261114-session02/heldout-reference.json'
read, save = shared.read, shared.save
transform, angle, rms = shared.transform, shared.angle, shared.rms


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def reference_for_camera(serial):
    """Prefer the saved baseline for this exact camera; retain legacy fallback."""
    if not serial.isalnum():
        raise ValueError('Camera serial must be alphanumeric')
    specific = ROOT/'config'/f'handeye-{serial}.json'
    if specific.exists():
        if read(specific).get('camera_serial') != serial:
            raise ValueError('标定基准相机序列号不一致 / Baseline camera serial mismatch')
        return specific
    return REFERENCE


def intrinsics(k):
    """Only OpenCV-compatible color geometry; zero distortion is model-independent."""
    out = {key: k[key] for key in ['width', 'height', 'fx', 'fy', 'ppx', 'ppy', 'coeffs']}
    model = k['model'].split('.')[-1]
    if not np.isfinite([out['fx'], out['fy'], out['ppx'], out['ppy'], *out['coeffs']]).all():
        raise ValueError('内参非法')
    if any(abs(c) > 1e-12 for c in out['coeffs']) and model != 'brown_conrady':
        raise ValueError('不支持当前彩色流畸变模型：'+model)
    out['model'] = 'none' if not any(abs(c) > 1e-12 for c in out['coeffs']) else 'brown_conrady'
    out['distortion_model_enum'] = 0 if out['model'] == 'none' else 4
    return out


def analyze(raw, meta, board):
    row, overlay = shared.analyze(raw, meta, board)
    if row['single_rms_px'] > 1 or row['corners'] < 12:
        raise ValueError(f"检测到 {row['corners']} 个角点 / corners，单图 RMS {row['single_rms_px']:.3f} px；要求 ≥12 个角点且 RMS ≤1 px / Required: ≥12 corners and RMS ≤1 px")
    return row, overlay


def validation(candidate, row):
    A, B = transform(row['A']), transform(row['B'])
    X, Y = transform(candidate['T_EE_camera']), transform(candidate['T_base_board'])
    pred = np.linalg.inv(A @ X) @ Y
    C = A @ X @ B
    v = dict(prediction_rms_px=rms(shared.project(pred, row['obj'], row['k'])-row['img']),
             board_origin_difference_mm=float(np.linalg.norm(C[:3, 3]-Y[:3, 3])*1000),
             board_rotation_difference_deg=angle(C, Y))
    v['passed'] = v['prediction_rms_px'] <= 2 and v['board_origin_difference_mm'] <= 3 and v['board_rotation_difference_deg'] <= 1
    return v


class WristStream:
    """One owner of the SDK pipeline; immutable, atomic frame packets."""
    def __init__(self, serial=None):
        self.serial = SERIAL if serial is None else serial
        self.lock = threading.Lock()
        self.packet = None
        self.error = '相机启动中'
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        pipeline = None
        try:
            import pyrealsense2 as rs
            pipeline = rs.pipeline()
            config = rs.config()
            config.enable_device(self.serial)
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
            profile = pipeline.start(config)
            serial = profile.get_device().get_info(rs.camera_info.serial_number)
            for _ in range(30):
                if self.stop.is_set():return
                pipeline.wait_for_frames(2000)
            while not self.stop.is_set():
                # Frame request boundary is retained: a sample requires a request AFTER pose read.
                while pipeline.poll_for_frames():pass
                request = time.monotonic()
                frames = pipeline.wait_for_frames(2000)
                color = frames.get_color_frame()
                if not color:raise ValueError('缺少彩色帧')
                host = time.monotonic()
                k = color.profile.as_video_stream_profile().intrinsics
                raw_k = {key: getattr(k, key) for key in ['width', 'height', 'fx', 'fy', 'ppx', 'ppy']}
                raw_k.update(model=str(k.model), coeffs=list(k.coeffs))
                raw = cv2.imencode('.png', np.asanyarray(color.get_data()))[1].tobytes()
                meta = dict(camera_serial=serial, intrinsics=intrinsics(raw_k), raw_color_intrinsics=raw_k,
                            frame_id=color.frame_number, color_timestamp_ms=color.timestamp,
                            timestamp_domain=str(color.get_frame_timestamp_domain()),
                            request_monotonic_s=request, host_monotonic_s=host, wall_time_s=time.time(),
                            camera_frame='color_optical', mode='real', synthetic=False)
                with self.lock:self.packet = (raw, meta); self.error = None
        except Exception as exc:
            with self.lock:self.packet = None; self.error = str(exc)
        finally:
            if pipeline is not None:
                try:pipeline.stop()
                except Exception:pass

    def frame(self, after=None):
        with self.lock:
            if self.error:raise ValueError(self.error)
            raw, meta = self.packet
            age = time.monotonic()-meta['host_monotonic_s']
            if age < 0 or age > .5 or (after is not None and meta['request_monotonic_s'] <= after):
                raise ValueError('等待新鲜彩色帧')
            return raw, copy.deepcopy(meta)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=6)
        if self.thread.is_alive():raise ValueError('相机线程仍未退出，请重启服务')


class RecordedLiveStream:
    """Read the live USB owner cache; never open a second camera connection."""
    def __init__(self, directory, serial):
        self.directory, self.serial = Path(directory), serial

    def frame(self, after=None):
        try:
            meta = read(self.directory/'latest.json')
            age = time.monotonic()-meta['host_monotonic_s']
            if meta['camera_serial'] != self.serial:
                raise ValueError('相机序列号不匹配 / Camera serial mismatch')
            if not 0 <= age <= .5 or (after is not None and meta.get('request_monotonic_s', -1) <= after):
                raise ValueError('等待新鲜彩色帧 / Waiting for a fresh frame')
            if after is not None:
                if meta.get('sdk_host_clock') != 'realtime' or not meta.get('global_timestamp_supported') or not meta.get('global_capture_realtime_us'):
                    raise ValueError('缺少有效曝光映射时间 / Missing mapped capture timestamp')
                capture_wall = meta['global_capture_realtime_us']/1e6
                mapped_capture_mono = capture_wall - (meta['host_dequeue_realtime_s']-meta['host_dequeue_monotonic_s'])
                if not 0 <= meta['host_dequeue_realtime_s']-capture_wall <= .5 or mapped_capture_mono <= after:
                    raise ValueError('曝光时间早于读取边界 / Capture predates state boundary')
                meta['mapped_capture_monotonic_s'] = mapped_capture_mono
                meta['pairing_boundary_monotonic_s'] = after
                meta['pairing_clock_basis'] = 'SDK global realtime mapped through host dequeue wall/monotonic pair'
            path = (self.directory/meta['file']).resolve()
            if path.parent != self.directory.resolve():raise ValueError('Invalid frame path')
            raw = path.read_bytes()
            decoded = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
            if decoded is None:raise ValueError('Image decode failed')
            meta.update(camera_frame='color_optical', mode='real', synthetic=False,
                        source='Gemini305_live_USB_owner')
            return cv2.imencode('.png', decoded)[1].tobytes(), meta
        except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError('等待相机新帧 / Waiting for camera frame') from exc

    def close(self):
        pass  # The independent preview owns the camera lifecycle.


STREAM_DIRECTORY = None


def configured_stream():
    return RecordedLiveStream(STREAM_DIRECTORY, SERIAL) if STREAM_DIRECTORY else WristStream()


class App(shared.App):
    def __init__(self, hardware=True, runs=None):
        super().__init__(False)
        self.hardware = hardware
        self.runs = Path(runs) if runs else ROOT/'runs'
        self.runs.mkdir(parents=True, exist_ok=True)
        self.streamer = None
        self.threads = []
        self.message = '请新建会话，或确认固定关系未变后导入当前 4 组'
        if hardware:
            self.camera = '启动中'; self.robot = '连接中'
            self.streamer = configured_stream()
            for target in [self.preview_loop, self.robot_loop]:
                t = threading.Thread(target=target, daemon=True);t.start();self.threads.append(t)

    def state(self):
        if not STREAM_DIRECTORY:
            return super().state()
        if not self.hardware:raise ValueError('测试模式禁止真机采集')
        with self.robot_lock:
            result = subprocess.run([str(ROOT/'native/build/fr3_timestamp_state'), '172.16.0.2', 'state'],
                                    capture_output=True, text=True, timeout=8)
        if result.returncode:raise ValueError('FCI 只读状态失败 / FCI read failed: '+result.stderr.strip())
        return json.loads(result.stdout)

    def frame(self, after=None):
        if not self.streamer:raise ValueError('测试模式禁止真机采集')
        return self.streamer.frame(after)

    def preview_loop(self):
        while not self.closed:
            try:
                raw, meta = self.frame()
                try:
                    row, jpg = analyze(raw, meta, read(ROOT/'config/board.json'))
                    quality = dict(corners=row['corners'], rms=row['single_rms_px'])
                except Exception as exc:
                    jpg = cv2.imencode('.jpg', cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR))[1].tobytes()
                    quality = {'error':str(exc)}
                with self.lock:self.preview=jpg;self.quality=quality;self.camera='已连接'
            except Exception as exc:
                with self.lock:self.camera=str(exc);self.preview=None
            time.sleep(.15)

    def new(self):
        folder = self.runs/('wrist-panel-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ'))
        folder.mkdir()
        s = dict(schema_version=1, mode='eye_in_hand_fixed_board', id=folder.name,
                 board_config=read(ROOT/'config/board.json'), camera_serial=SERIAL,
                 rows=[], samples=[], heldout_samples=[], status='collecting', candidate=None,
                 motion_sent=False, uses_global_camera=False)
        if REFERENCE.exists():
            ref = read(REFERENCE)
            if ref['camera_serial'] == SERIAL:
                shutil.copy2(REFERENCE, folder/'old-handeye.json')
                s['old_reference_sha256'] = digest(folder/'old-handeye.json')
        with self.lock:self.folder=folder;self.session=s;self.draft=None
        self.persist();self.message='会话已创建：桌上的板、基座和相机安装关系须全程固定'

    def invalidate(self):
        super().invalidate()

    def candidate(self):
        s = self.session
        if not s or not s.get('candidate'):raise ValueError('请先完成求解')
        p = self.folder/s['candidate']
        if p.parent != self.folder or digest(p) != s['candidate_sha256']:raise ValueError('候选参数文件已改变')
        return read(p)

    def check_configuration(self, meta, states):
        shared.stationary(states)
        s = self.session
        if meta['camera_serial'] != SERIAL:raise ValueError('相机序列号不匹配')
        if s.get('F_T_EE') is not None and not np.allclose(states[-1]['F_T_EE'], s['F_T_EE'], atol=1e-7, rtol=0):
            raise ValueError('EE 配置改变，请新建会话')
        if s.get('intrinsics') is not None and meta['intrinsics'] != s['intrinsics']:
            raise ValueError('彩色流内参改变，请新建会话')

    def capture(self, role):
        if not self.session:raise ValueError('请先新建或导入会话')
        if role not in ['fit','heldout']:raise ValueError('采样类型错误')
        c = self.candidate() if role == 'heldout' else None
        states = []; start = time.monotonic()
        while time.monotonic()-start < 1:
            states.append(self.state());shared.stationary(states);time.sleep(.15)
        states.append(self.state());boundary=time.monotonic();deadline=boundary+3
        while True:
            try:raw,meta=self.frame(boundary);break
            except ValueError:
                if time.monotonic()>deadline:raise ValueError('无法获取位姿读取后的新帧，采样取消')
                time.sleep(.05)
        states.append(self.state());self.check_configuration(meta,states)
        row, overlay = analyze(raw, meta, self.session['board_config'])
        A = transform(states[-1]['T_base_ee'])
        if shared.duplicate(A,self.session['rows']):raise ValueError('姿态重复：移动至少 10 mm 或转动至少 5°')
        index = max([r['index'] for r in self.session['rows']]+[int(p.name.split('-')[-1]) for p in self.folder.glob('sample-*') if p.is_dir()]+[0])+1
        row.update(A=A.tolist(),index=index,role=role,excluded=False,frame_id=meta['frame_id'],
                   opencv_projection=shared.project(np.array(row['B']),row['obj'],row['k']).tolist(),
                   acquisition_check='one_second_stationarity_and_fresh_frame')
        if c:
            row['validation']=dict(**validation(c,row),candidate_sha256=self.session['candidate_sha256'])
        p=self.folder/f'sample-{index:03d}';p.mkdir()
        (p/'rgb.png').write_bytes(raw);(p/'overlay.jpg').write_bytes(overlay)
        save(p/'observation.json',meta);save(p/'robot_states.json',states);save(p/'sample.json',row)
        with self.lock:
            if role=='fit':self.invalidate()
            else:self.session['heldout_samples'].append(index)
            self.session['rows'].append(row)
            self.session.update(F_T_EE=states[-1]['F_T_EE'],intrinsics=meta['intrinsics'])
            self.refresh_membership()
        self.persist();self.message=f'已保存第 {index} 组'+('，独立验证' if c else '，拟合姿态')

    def refresh_membership(self):
        s=self.session
        s['samples']=[f"sample-{r['index']:03d}" for r in s['rows'] if r['role']=='fit' and not r['excluded']]
        if s['candidate']:
            vals=[r['validation'] for r in s['rows'] if r['index'] in s['heldout_samples']]
            s['status']='consistency_passed' if len(vals)>=3 and all(v['passed'] for v in vals) else ('validation_pending_or_failed' if vals else 'candidate_ready')

    def import_current(self, confirmed=False):
        if not confirmed:raise ValueError('请确认板、基座和相机安装关系未改变')
        source=IMPORT_SOURCE;manifest=read(source/'samples.json')
        if manifest['camera_serial']!=SERIAL or manifest['board']!=read(ROOT/'config/board.json') or len(manifest['samples'])!=4:
            raise ValueError('导入来源须为指定的 4 组腕部采样')
        prepared=[];baseline=None
        for i, sample in enumerate(manifest['samples'],1):
            p=Path(sample['observation_dir']).resolve()
            if p.parent!=source.resolve():raise ValueError('来源目录不属于指定会话')
            o=read(p/'observation.json');pair=read(p/'robot-pairing.json')
            if len(pair)!=2 or o['camera_serial']!=SERIAL or o.get('synthetic') or o.get('mode')!='real':raise ValueError('缺少真实位姿配对记录')
            states=[entry['state'] for entry in pair];shared.stationary(states)
            if not pair[0]['return_monotonic_s']<=o['host_monotonic_s']<=pair[1]['request_monotonic_s']:raise ValueError('图像不在机器人前后读取时间之间')
            np.testing.assert_allclose(states[-1]['T_base_ee'],o['robot_state']['T_base_ee'],atol=1e-9,rtol=0)
            np.testing.assert_allclose(states[-1]['F_T_EE'],manifest['F_T_EE'],atol=1e-7,rtol=0)
            meta=dict(o,intrinsics=intrinsics(o['intrinsics']),frame_id=o['color_frame_number'])
            if baseline is not None and meta['intrinsics']!=baseline:raise ValueError('导入样本内参不一致')
            baseline=meta['intrinsics'];raw=(p/'rgb.png').read_bytes();row,jpg=analyze(raw,meta,manifest['board'])
            if abs(row['single_rms_px']-sample['reprojection_rms_px'])>.01 or row['corners']!=sample['corner_count']:raise ValueError('原始图像质量与记录不一致')
            A=transform(states[-1]['T_base_ee'])
            if shared.duplicate(A,[x[1] for x in prepared]):raise ValueError('导入数据含重复姿态')
            hashes={f.name:digest(f) for f in p.iterdir() if f.is_file()}
            row.update(A=A.tolist(),index=i,role='fit',excluded=False,frame_id=meta['frame_id'],
                       opencv_projection=shared.project(np.array(row['B']),row['obj'],row['k']).tolist(),
                       source=str(p),source_sha256=hashes,
                       acquisition_check='legacy_pre_post_pose_bracket_only_not_one_second_window')
            prepared.append((p,row,meta,jpg,states))
        previous=(self.folder,self.session)
        try:
            self.new()
            for p,row,meta,jpg,states in prepared:
                dest=self.folder/f"sample-{row['index']:03d}";dest.mkdir()
                shutil.copytree(p,dest/'original')
                for name,h in row['source_sha256'].items():
                    if digest(dest/'original'/name)!=h:raise ValueError('导入文件校验失败')
                shutil.copy2(p/'rgb.png',dest/'rgb.png');(dest/'overlay.jpg').write_bytes(jpg)
                save(dest/'observation.json',meta);save(dest/'robot_states.json',states);save(dest/'sample.json',row)
                self.session['rows'].append(row)
            self.session.update(F_T_EE=manifest['F_T_EE'],intrinsics=baseline,
                                imported_from=str(source),import_source_manifest_sha256=digest(source/'samples.json'),
                                fixed_setup_confirmed_at=datetime.now(timezone.utc).isoformat())
            shutil.copy2(source/'samples.json',self.folder/'import-source-manifest.json')
            self.refresh_membership();self.persist();self.message='已导入 4 组，可继续采第 5 组；旧样本仅有原始前后位姿检查'
        except Exception:
            if self.folder!=previous[0]:save(self.folder/'import-failed.json',{'status':'incomplete_import_do_not_resume'})
            self.folder,self.session=previous
            raise

    def resume(self, name, confirmed=False):
        if not confirmed:raise ValueError('请确认会话期间板、基座和相机安装关系未改变')
        if not isinstance(name,str) or Path(name).name!=name or not name.startswith('wrist-panel-'):raise ValueError('无效会话')
        folder=self.runs/name;s=read(folder/'session.json')
        if (folder/'import-failed.json').exists() or s.get('mode')!='eye_in_hand_fixed_board' or s.get('schema_version')!=1:raise ValueError('会话类型不匹配或导入未完成')
        if s.get('camera_serial')!=SERIAL or s['board_config']!=read(ROOT/'config/board.json'):raise ValueError('相机或板配置不匹配')
        for row in s['rows']:
            transform(row['A']);transform(row['B'])
            if not (folder/f"sample-{row['index']:03d}"/'rgb.png').is_file():raise ValueError('会话原始图像缺失')
        if s.get('candidate') and (Path(s['candidate']).name!=s['candidate'] or digest(folder/s['candidate'])!=s['candidate_sha256']):raise ValueError('候选哈希不匹配')
        with self.lock:self.folder=folder;self.session=s;self.draft=None
        self.message='会话已恢复；采样时将重新检查设备、内参和 EE 配置'

    def fit(self):
        if not self.session:raise ValueError('请先创建会话')
        rows=copy.deepcopy([r for r in self.session['rows'] if r['role']=='fit' and not r['excluded']])
        if len(rows)<12:raise ValueError('至少需要 12 个拟合姿态')
        if shared.diversity(rows)[1]<.15:raise ValueError('绕两个独立轴的旋转覆盖不足')
        self.invalidate();self.persist()
        As=[transform(r['A']) for r in rows];Bs=[transform(r['B']) for r in rows]
        rot,t=cv2.calibrateHandEye([a[:3,:3] for a in As],[a[:3,3] for a in As],[b[:3,:3] for b in Bs],[b[:3,3] for b in Bs],method=cv2.CALIB_HAND_EYE_PARK)
        X=np.eye(4);X[:3,:3]=rot;X[:3,3]=t.ravel();transform(X)
        with tempfile.TemporaryDirectory(dir=self.temp.name) as scratch:
            work=Path(scratch)
            save(work/'solver-input.json',dict(rows=rows,initial_X=X.tolist()))
            result_path=work/'solver-result.json'
            if result_path.exists():result_path.unlink()
            self.job=subprocess.Popen([str(ROOT/'.venv-collision/bin/python'),str(ROOT/'tools/solve_wrist_panel.py'),str(work)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            with (self.folder/'solver.log').open('w') as log:
                for line in self.job.stdout:
                    log.write(line);log.flush()
                    if line.startswith('PROGRESS'):self.message='留一验证 '+line.removeprefix('PROGRESS').strip()
            code=self.job.wait();self.job.stdout.close()
            if code:raise ValueError('求解失败，参见 solver.log')
            c=read(result_path)
        if not c['success'] or len(c['leave_one_out'])!=len(rows) or not all(r['fit_success'] for r in c['leave_one_out']):raise ValueError('优化或留一验证失败')
        transform(c['T_EE_camera']);transform(c['T_base_board'])
        c.update(camera_serial=SERIAL,F_T_EE=self.session['F_T_EE'],board_config=self.session['board_config'],
                 intrinsics=self.session['intrinsics'],parent_frame='EE',camera_frame='color_optical',units='meters',uses_global_camera=False)
        self.stage_result(c)

    def old_comparison(self):
        if not self.session or not (self.folder/'old-handeye.json').exists():return None
        ref=read(self.folder/'old-handeye.json')
        if digest(self.folder/'old-handeye.json')!=self.session['old_reference_sha256']:return {'error':'旧参考文件哈希改变'}
        if self.session.get('F_T_EE') is not None and not np.allclose(ref['F_T_EE'],self.session['F_T_EE'],atol=1e-7,rtol=0):return {'error':'旧参考 EE 配置不一致，无法比较'}
        rows=[r for r in self.session['rows'] if not r['excluded']]
        if len(rows)<2:return {'sample_count':len(rows)}
        X=transform(ref['T_EE_camera']);poses=[np.array(r['A'])@X@np.array(r['B']) for r in rows]
        return dict(sample_count=len(rows),max_pairwise_origin_mm=max(float(np.linalg.norm(a[:3,3]-b[:3,3])*1000) for a in poses for b in poses),
                    max_pairwise_rotation_deg=max(angle(a,b) for a in poses for b in poses),
                    note='多姿态板位姿散布，仅用于诊断；不是绝对精度或独立验证结论')

    def persist(self):
        with self.lock:
            save(self.folder/'session.json',self.session)
            save(self.folder/'old-parameter-comparison.json',self.old_comparison())
            save(self.folder/'validation-report.json',dict(candidate_sha256=self.session.get('candidate_sha256'),
                 status=self.session['status'],thresholds=dict(prediction_rms_px=2,board_origin_difference_mm=3,board_rotation_difference_deg=1),
                 samples=[dict(index=r['index'],**r['validation']) for r in self.session['rows'] if r['index'] in self.session['heldout_samples']],
                 calibration_deployed=False,note='工程一致性筛选，不代表绝对定位精度认证'))

    def launch(self, action, data):
        with self.lock:
            if self.busy:raise ValueError('操作进行中，请勿重复点击')
            self.busy=True;self.message='处理中…'
        def work():
            try:
                from calibration_lock import calibration_or_return
                with calibration_or_return():
                 if action=='new':self.new()
                 elif action=='import':self.import_current(data.get('confirmed') is True)
                 elif action=='resume':self.resume(data.get('session'),data.get('confirmed') is True)
                 elif action=='capture':self.capture(data.get('role','fit'))
                 elif action=='fit':self.fit()
                 elif action=='save':self.save_result(data)
                 elif action=='exclude':
                     if not self.session:raise ValueError('没有会话')
                     with self.lock:
                         row=next(r for r in self.session['rows'] if r['index']==int(data['index']) and r['role']=='fit')
                         row['excluded']=not row['excluded'];self.invalidate();self.refresh_membership()
                     self.persist();self.message='样本已更新，旧候选与验证已过期'
                 elif action=='reconnect':
                     if not self.hardware:raise ValueError('测试模式禁止连接设备')
                     if self.streamer:self.streamer.close()
                     self.streamer=configured_stream();self.message='正在重新连接腕部相机'
                 else:raise ValueError('未知操作')
            except Exception as exc:self.message='操作未完成：'+str(exc)
            finally:
                with self.lock:self.busy=False
        threading.Thread(target=work,daemon=True).start()

    def status(self):
        with self.lock:
            out=super().status()
            out['old_comparison']=self.old_comparison()
            out['sessions']=[p.parent.name for p in sorted(self.runs.glob('wrist-panel-*/session.json'),reverse=True) if not (p.parent/'import-failed.json').exists()]
            try:out['import_available']=read(IMPORT_SOURCE/'samples.json').get('camera_serial')==SERIAL
            except (OSError,ValueError):out['import_available']=False
            out['camera_serial']=SERIAL
            out['board_config']=self.session['board_config'] if self.session else read(ROOT/'config/board.json')
            return out

    def export(self):
        with self.lock:
            if self.busy or not self.folder:raise ValueError('没有可导出的空闲会话')
            self.persist();buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
                for f in sorted(self.folder.rglob('*')):
                    if f.is_file() and not f.is_symlink():z.write(f,str(f.relative_to(self.folder)))
            return buf.getvalue()

    def close(self):
        self.closed=True
        if self.streamer:self.streamer.close()
        super().close()
        for t in self.threads:t.join(timeout=2)


class Handler(shared.Handler):
    def do_GET(self):
        path=self.path.split('?')[0]
        files={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
        try:
            if path in files:
                mime={'/':'text/html; charset=utf-8','/app.js':'text/javascript; charset=utf-8','/style.css':'text/css'}[path]
                return self.send((ROOT/'wrist_calibration_ui'/files[path]).read_bytes(),mime)
            if path=='/api/export':return self.send(self.server.app.export(),'application/zip')
            return super().do_GET()
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception as exc:self.send({'error':str(exc)},code=409)

    def do_POST(self):
        try:
            host=self.headers.get('Host');origin=self.headers.get('Origin')
            if host not in [f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'] or (origin and origin!=f'http://{host}'):
                return self.send({'error':'Only local same-origin requests allowed'},code=403)
            length=int(self.headers.get('Content-Length','0'))
            if not 0<=length<=4096:raise ValueError('请求大小非法')
            data=json.loads(self.rfile.read(length) or b'{}')
            action=self.path.removeprefix('/api/')
            if action not in ['new','import','resume','capture','fit','save','exclude','reconnect']:raise ValueError('未知操作')
            self.server.app.launch_current(action,data);self.send({'accepted':True},code=202)
        except Exception as exc:self.send({'error':str(exc)},code=409)


def main():
    global SERIAL, STREAM_DIRECTORY, REFERENCE
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8767);parser.add_argument('--no-hardware',action='store_true')
    parser.add_argument('--serial', default=SERIAL, help='Exact wrist camera serial for this calibration session')
    parser.add_argument('--frame-directory', type=Path, help='Existing Gemini 305 live owner cache')
    args=parser.parse_args()
    STREAM_DIRECTORY=args.frame_directory
    if not args.serial.isalnum():parser.error('Camera serial must be alphanumeric')
    SERIAL=args.serial
    REFERENCE=reference_for_camera(SERIAL)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);app=App(not args.no_hardware);server.app=app
    print(f'腕部手眼标定看板：http://127.0.0.1:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close();app.close()


if __name__=='__main__':main()
