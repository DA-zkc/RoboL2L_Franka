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

ROOT = shared.ROOT
SERIAL = 'ExampleWrist'
IMPORT_SOURCE = None
REFERENCE = None
read, save = shared.read, shared.save
transform, angle, rms = shared.transform, shared.angle, shared.rms


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def reference_for_camera(serial):
    """Prefer the saved baseline for this exact camera; retain legacy fallback."""
    if not serial.isalnum():
        raise ValueError('Camera serial must be alphanumeric')
    specific = shared.WORKSPACE/'references'/f'handeye-{serial}.json'
    if specific.exists():
        if read(specific).get('camera_serial') != serial:
            raise ValueError('Baseline camera serial mismatch.')
        return specific
    return None


def intrinsics(k):
    """Only OpenCV-compatible color geometry; zero distortion is model-independent."""
    out = {key: k[key] for key in ['width', 'height', 'fx', 'fy', 'ppx', 'ppy', 'coeffs']}
    model = k['model'].split('.')[-1]
    if not np.isfinite([out['fx'], out['fy'], out['ppx'], out['ppy'], *out['coeffs']]).all():
        raise ValueError('Invalid camera intrinsics.')
    if any(abs(c) > 1e-12 for c in out['coeffs']) and model != 'brown_conrady':
        raise ValueError('Unsupported color-stream distortion model: '+model)
    out['model'] = 'none' if not any(abs(c) > 1e-12 for c in out['coeffs']) else 'brown_conrady'
    out['distortion_model_enum'] = 0 if out['model'] == 'none' else 4
    return out


def analyze(raw, meta, board):
    row, overlay = shared.analyze(raw, meta, board)
    if row['single_rms_px'] > 1 or row['corners'] < 12:
        raise ValueError(f"Detected {row['corners']} corners with reprojection RMS {row['single_rms_px']:.3f} px. Require at least 12 corners and at most 1 px RMS.")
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
        self.error = 'Starting the camera.'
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
                if not color:raise ValueError('No color frame available.')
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
                raise ValueError('Waiting for a fresh color frame.')
            return raw, copy.deepcopy(meta)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=6)
        if self.thread.is_alive():raise ValueError('The camera thread is still running. Restart the workbench.')


class RecordedLiveStream:
    """Read the live USB owner cache; never open a second camera connection."""
    def __init__(self, directory, serial):
        self.directory, self.serial = Path(directory), serial

    def frame(self, after=None):
        try:
            meta = read(self.directory/'latest.json')
            age = time.monotonic()-meta['host_monotonic_s']
            if meta['camera_serial'] != self.serial:
                raise ValueError('Camera serial mismatch.')
            if not 0 <= age <= .5 or (after is not None and meta.get('request_monotonic_s', -1) <= after):
                raise ValueError('Waiting for a fresh frame.')
            if after is not None:
                if meta.get('sdk_host_clock') != 'realtime' or not meta.get('global_timestamp_supported') or not meta.get('global_capture_realtime_us'):
                    raise ValueError('Missing mapped capture timestamp.')
                capture_wall = meta['global_capture_realtime_us']/1e6
                mapped_capture_mono = capture_wall - (meta['host_dequeue_realtime_s']-meta['host_dequeue_monotonic_s'])
                if not 0 <= meta['host_dequeue_realtime_s']-capture_wall <= .5 or mapped_capture_mono <= after:
                    raise ValueError('The frame predates the robot state read.')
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
            raise ValueError('Waiting for a fresh camera frame.') from exc

    def close(self):
        pass  # The independent preview owns the camera lifecycle.


class OwnedGeminiStream(RecordedLiveStream):
    """Start the read-only USB producer and use the same pairing checks as an external cache."""

    def __init__(self, serial):
        cache = tempfile.TemporaryDirectory(prefix='gemini305-calibration-')
        super().__init__(cache.name, serial)
        try:
            self.process = subprocess.Popen(
                [str(ROOT/'native/build/gemini305_stream'), cache.name, serial],
                stdout=subprocess.DEVNULL,
            )
        except OSError:
            cache.cleanup()
            raise
        self.cache = cache

    def frame(self, after=None):
        if self.process.poll() is not None:
            raise ValueError('Wrist camera reader exited. Check that the camera is available.')
        return super().frame(after)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.cache.cleanup()


STREAM_DIRECTORY = None
OWN_GEMINI_STREAM = False


def configured_stream():
    if STREAM_DIRECTORY:
        return RecordedLiveStream(STREAM_DIRECTORY, SERIAL)
    if OWN_GEMINI_STREAM:
        return OwnedGeminiStream(SERIAL)
    return WristStream()


class App(shared.App):
    def __init__(self, hardware=True, runs=None):
        super().__init__(False)
        self.hardware = hardware
        self.runs = Path(runs) if runs else shared.WORKSPACE/'runs'
        self.runs.mkdir(parents=True, exist_ok=True)
        self.streamer = None
        self.threads = []
        self.message = 'Create a session or resume a saved session with the same mounting.'
        if hardware:
            if not shared.ROBOT_IP or SERIAL == 'ExampleWrist':raise ValueError('Provide robot address and exact camera serial before connecting')
            self.camera = 'Starting'; self.robot = 'Connecting'
            self.streamer = configured_stream()
            for target in [self.preview_loop, self.robot_loop]:
                t = threading.Thread(target=target, daemon=True);t.start();self.threads.append(t)

    def state(self):
        if not (STREAM_DIRECTORY or OWN_GEMINI_STREAM):
            return super().state()
        if not self.hardware:raise ValueError('Live capture is unavailable in preview mode.')
        with self.robot_lock:
            result = subprocess.run([str(ROOT/'native/build/fr3_timestamp_state'), shared.ROBOT_IP, 'state'],
                                    capture_output=True, text=True, timeout=8)
        if result.returncode:raise ValueError('Unable to read FCI state: '+result.stderr.strip())
        return json.loads(result.stdout)

    def frame(self, after=None):
        if not self.streamer:raise ValueError('Live capture is unavailable in preview mode.')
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
                with self.lock:self.preview=jpg;self.quality=quality;self.camera='Connected'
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
        if REFERENCE is not None and REFERENCE.is_file():
            ref = read(REFERENCE)
            if ref['camera_serial'] == SERIAL:
                shutil.copy2(REFERENCE, folder/'old-handeye.json')
                s['old_reference_sha256'] = digest(folder/'old-handeye.json')
        with self.lock:self.folder=folder;self.session=s;self.draft=None
        self.persist();self.message='Session created. Keep the board, robot base and wrist camera mount fixed.'

    def invalidate(self):
        super().invalidate()

    def candidate(self):
        s = self.session
        if not s or not s.get('candidate'):raise ValueError('Solve and save the calibration candidate first.')
        p = self.folder/s['candidate']
        if p.parent != self.folder or digest(p) != s['candidate_sha256']:raise ValueError('The saved calibration candidate changed.')
        return read(p)

    def check_configuration(self, meta, states):
        shared.stationary(states)
        s = self.session
        if meta['camera_serial'] != SERIAL:raise ValueError('Camera serial mismatch.')
        if s.get('F_T_EE') is not None and not np.allclose(states[-1]['F_T_EE'], s['F_T_EE'], atol=1e-7, rtol=0):
            raise ValueError('The end-effector configuration changed. Start a new session.')
        if s.get('intrinsics') is not None and meta['intrinsics'] != s['intrinsics']:
            raise ValueError('The active color intrinsics changed. Start a new session.')

    def capture(self, role):
        if not self.session:raise ValueError('Create or resume a session first.')
        if role not in ['fit','heldout']:raise ValueError('Invalid sample type.')
        c = self.candidate() if role == 'heldout' else None
        states = []; start = time.monotonic()
        while time.monotonic()-start < 1:
            states.append(self.state());shared.stationary(states);time.sleep(.15)
        states.append(self.state());boundary=time.monotonic();deadline=boundary+3
        while True:
            try:raw,meta=self.frame(boundary);break
            except ValueError:
                if time.monotonic()>deadline:raise ValueError('No fresh frame arrived after the pose read. Capture cancelled.')
                time.sleep(.05)
        states.append(self.state());self.check_configuration(meta,states)
        row, overlay = analyze(raw, meta, self.session['board_config'])
        A = transform(states[-1]['T_base_ee'])
        if shared.duplicate(A,self.session['rows']):raise ValueError('Duplicate pose. Move at least 10 mm or rotate at least 5°.')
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
        self.persist();self.message=f'Saved sample {index}'+(', independent check' if c else ', fit pose')

    def refresh_membership(self):
        s=self.session
        s['samples']=[f"sample-{r['index']:03d}" for r in s['rows'] if r['role']=='fit' and not r['excluded']]
        if s['candidate']:
            vals=[r['validation'] for r in s['rows'] if r['index'] in s['heldout_samples']]
            s['status']='consistency_passed' if len(vals)>=3 and all(v['passed'] for v in vals) else ('validation_pending_or_failed' if vals else 'candidate_ready')

    def import_current(self, confirmed=False):
        if not confirmed:raise ValueError('Confirm the board, robot base and camera mounts have stayed fixed.')
        source=IMPORT_SOURCE
        if source is None: raise ValueError('Select an existing checked sample directory')
        manifest=read(source/'samples.json')
        if manifest['camera_serial']!=SERIAL or manifest['board']!=read(ROOT/'config/board.json') or len(manifest['samples'])!=4:
            raise ValueError('The import requires the original set of four wrist samples.')
        prepared=[];baseline=None
        for i, sample in enumerate(manifest['samples'],1):
            p=Path(sample['observation_dir']).resolve()
            if p.parent!=source.resolve():raise ValueError('The source folder belongs to a different session.')
            o=read(p/'observation.json');pair=read(p/'robot-pairing.json')
            if len(pair)!=2 or o['camera_serial']!=SERIAL or o.get('synthetic') or o.get('mode')!='real':raise ValueError('Missing paired physical pose records.')
            states=[entry['state'] for entry in pair];shared.stationary(states)
            if not pair[0]['return_monotonic_s']<=o['host_monotonic_s']<=pair[1]['request_monotonic_s']:raise ValueError('The image timestamp falls outside the recorded robot state interval.')
            np.testing.assert_allclose(states[-1]['T_base_ee'],o['robot_state']['T_base_ee'],atol=1e-9,rtol=0)
            np.testing.assert_allclose(states[-1]['F_T_EE'],manifest['F_T_EE'],atol=1e-7,rtol=0)
            meta=dict(o,intrinsics=intrinsics(o['intrinsics']),frame_id=o['color_frame_number'])
            if baseline is not None and meta['intrinsics']!=baseline:raise ValueError('Imported samples use different camera intrinsics.')
            baseline=meta['intrinsics'];raw=(p/'rgb.png').read_bytes();row,jpg=analyze(raw,meta,manifest['board'])
            if abs(row['single_rms_px']-sample['reprojection_rms_px'])>.01 or row['corners']!=sample['corner_count']:raise ValueError('Source image quality differs from the saved record.')
            A=transform(states[-1]['T_base_ee'])
            if shared.duplicate(A,[x[1] for x in prepared]):raise ValueError('The imported samples contain duplicate poses.')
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
                    if digest(dest/'original'/name)!=h:raise ValueError('An imported file failed verification.')
                shutil.copy2(p/'rgb.png',dest/'rgb.png');(dest/'overlay.jpg').write_bytes(jpg)
                save(dest/'observation.json',meta);save(dest/'robot_states.json',states);save(dest/'sample.json',row)
                self.session['rows'].append(row)
            self.session.update(F_T_EE=manifest['F_T_EE'],intrinsics=baseline,
                                imported_from=str(source),import_source_manifest_sha256=digest(source/'samples.json'),
                                fixed_setup_confirmed_at=datetime.now(timezone.utc).isoformat())
            shutil.copy2(source/'samples.json',self.folder/'import-source-manifest.json')
            self.refresh_membership();self.persist();self.message='Four poses imported. Capture another pose to continue. The original samples use their recorded before-and-after pose checks.'
        except Exception:
            if self.folder!=previous[0]:save(self.folder/'import-failed.json',{'status':'incomplete_import_do_not_resume'})
            self.folder,self.session=previous
            raise

    def resume(self, name, confirmed=False):
        if not confirmed:raise ValueError('Confirm the board, base and camera mounting have stayed fixed since this session started.')
        if not isinstance(name,str) or Path(name).name!=name or not name.startswith('wrist-panel-'):raise ValueError('Invalid session.')
        folder=self.runs/name;s=read(folder/'session.json')
        if (folder/'import-failed.json').exists() or s.get('mode')!='eye_in_hand_fixed_board' or s.get('schema_version')!=1:raise ValueError('The session type differs or the import is incomplete.')
        if s.get('camera_serial')!=SERIAL or s['board_config']!=read(ROOT/'config/board.json'):raise ValueError('The camera or board configuration differs.')
        for row in s['rows']:
            transform(row['A']);transform(row['B'])
            if not (folder/f"sample-{row['index']:03d}"/'rgb.png').is_file():raise ValueError('The original session image is missing.')
        if s.get('candidate') and (Path(s['candidate']).name!=s['candidate'] or digest(folder/s['candidate'])!=s['candidate_sha256']):raise ValueError('The candidate digest differs from the saved session.')
        with self.lock:self.folder=folder;self.session=s;self.draft=None
        self.message='Session resumed. Capture will check the camera, intrinsics and end-effector configuration.'

    def fit(self):
        if not self.session:raise ValueError('Create a session first.')
        rows=copy.deepcopy([r for r in self.session['rows'] if r['role']=='fit' and not r['excluded']])
        if len(rows)<12:raise ValueError('Capture at least 12 fit poses.')
        if shared.diversity(rows)[1]<.15:raise ValueError('Collect more rotation about two independent axes.')
        self.invalidate();self.persist()
        As=[transform(r['A']) for r in rows];Bs=[transform(r['B']) for r in rows]
        rot,t=cv2.calibrateHandEye([a[:3,:3] for a in As],[a[:3,3] for a in As],[b[:3,:3] for b in Bs],[b[:3,3] for b in Bs],method=cv2.CALIB_HAND_EYE_PARK)
        X=np.eye(4);X[:3,:3]=rot;X[:3,3]=t.ravel();transform(X)
        with tempfile.TemporaryDirectory(dir=self.temp.name) as scratch:
            work=Path(scratch)
            save(work/'solver-input.json',dict(rows=rows,initial_X=X.tolist()))
            result_path=work/'solver-result.json'
            if result_path.exists():result_path.unlink()
            self.job=subprocess.Popen([str(shared.SOLVER_PYTHON),str(ROOT/'tools/solve_wrist_panel.py'),str(work)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            with (self.folder/'solver.log').open('w') as log:
                for line in self.job.stdout:
                    log.write(line);log.flush()
                    if line.startswith('PROGRESS'):self.message='Leave-one-out check '+line.removeprefix('PROGRESS').strip()
            code=self.job.wait();self.job.stdout.close()
            if code:raise ValueError('The solver failed. See solver.log for details.')
            c=read(result_path)
        if not c['success'] or len(c['leave_one_out'])!=len(rows) or not all(r['fit_success'] for r in c['leave_one_out']):raise ValueError('Optimization or a leave-one-out check failed.')
        transform(c['T_EE_camera']);transform(c['T_base_board'])
        c.update(camera_serial=SERIAL,F_T_EE=self.session['F_T_EE'],board_config=self.session['board_config'],
                 intrinsics=self.session['intrinsics'],parent_frame='EE',camera_frame='color_optical',units='meters',uses_global_camera=False)
        self.stage_result(c)

    def old_comparison(self):
        if not self.session or not (self.folder/'old-handeye.json').exists():return None
        ref=read(self.folder/'old-handeye.json')
        if digest(self.folder/'old-handeye.json')!=self.session['old_reference_sha256']:return {'error':'The baseline file digest changed.'}
        if self.session.get('F_T_EE') is not None and not np.allclose(ref['F_T_EE'],self.session['F_T_EE'],atol=1e-7,rtol=0):return {'error':'The baseline uses a different end-effector configuration.'}
        rows=[r for r in self.session['rows'] if not r['excluded']]
        if len(rows)<2:return {'sample_count':len(rows)}
        X=transform(ref['T_EE_camera']);poses=[np.array(r['A'])@X@np.array(r['B']) for r in rows]
        return dict(sample_count=len(rows),max_pairwise_origin_mm=max(float(np.linalg.norm(a[:3,3]-b[:3,3])*1000) for a in poses for b in poses),
                    max_pairwise_rotation_deg=max(angle(a,b) for a in poses for b in poses),
                    note='Diagnostic spread of board poses across the recorded views.')

    def persist(self):
        with self.lock:
            save(self.folder/'session.json',self.session)
            save(self.folder/'old-parameter-comparison.json',self.old_comparison())
            save(self.folder/'validation-report.json',dict(candidate_sha256=self.session.get('candidate_sha256'),
                 status=self.session['status'],thresholds=dict(prediction_rms_px=2,board_origin_difference_mm=3,board_rotation_difference_deg=1),
                 samples=[dict(index=r['index'],**r['validation']) for r in self.session['rows'] if r['index'] in self.session['heldout_samples']],
                 calibration_deployed=False,note='Consistency checks for this mount and camera configuration.'))

    def launch(self, action, data):
        with self.lock:
            if self.busy:raise ValueError('Wait for the current operation to finish.')
            self.busy=True;self.message='Working…'
        def work():
            try:
                with shared.workbench_interlock(self.hardware):
                 if action=='new':self.new()
                 elif action=='import':self.import_current(data.get('confirmed') is True)
                 elif action=='resume':self.resume(data.get('session'),data.get('confirmed') is True)
                 elif action=='capture':self.capture(data.get('role','fit'))
                 elif action=='fit':self.fit()
                 elif action=='save':self.save_result(data)
                 elif action=='exclude':
                     if not self.session:raise ValueError('There is no active session.')
                     with self.lock:
                         row=next(r for r in self.session['rows'] if r['index']==int(data['index']) and r['role']=='fit')
                         row['excluded']=not row['excluded'];self.invalidate();self.refresh_membership()
                     self.persist();self.message='Samples updated. Solve again and collect new independent checks.'
                 elif action=='reconnect':
                     if not self.hardware:raise ValueError('Devices are disconnected in preview mode.')
                     if self.streamer:self.streamer.close()
                     self.streamer=configured_stream();self.message='Reconnecting the wrist camera.'
                 else:raise ValueError('Unknown operation.')
            except Exception as exc:self.message='Operation failed: '+str(exc)
            finally:
                with self.lock:self.busy=False
        threading.Thread(target=work,daemon=True).start()

    def status(self):
        with self.lock:
            out=super().status()
            out['old_comparison']=self.old_comparison()
            out['sessions']=[p.parent.name for p in sorted(self.runs.glob('wrist-panel-*/session.json'),reverse=True) if not (p.parent/'import-failed.json').exists()]
            try:out['import_available']=IMPORT_SOURCE is not None and read(IMPORT_SOURCE/'samples.json').get('camera_serial')==SERIAL
            except (OSError,ValueError):out['import_available']=False
            out['camera_serial']=SERIAL
            out['board_config']=self.session['board_config'] if self.session else read(ROOT/'config/board.json')
            return out

    def export(self):
        with self.lock:
            if self.busy or not self.folder:raise ValueError('Open an idle calibration session to export it.')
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
                return self.send((shared.UI/files[path]).read_bytes(),mime)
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
            if not 0<=length<=4096:raise ValueError('Invalid request size.')
            data=json.loads(self.rfile.read(length) or b'{}')
            action=self.path.removeprefix('/api/')
            if action not in ['new','import','resume','capture','fit','save','exclude','reconnect']:raise ValueError('Unknown operation.')
            self.server.app.launch_current(action,data);self.send({'accepted':True},code=202)
        except Exception as exc:self.send({'error':str(exc)},code=409)


def main():
    global SERIAL, STREAM_DIRECTORY, OWN_GEMINI_STREAM, REFERENCE, IMPORT_SOURCE
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8767);parser.add_argument('--no-hardware',action='store_true')
    parser.add_argument('--serial', help='Exact wrist camera serial for this calibration session')
    parser.add_argument('--reference',type=Path, help='Existing camera-bound reference JSON')
    parser.add_argument('--import-source',type=Path, help='Existing checked sample directory')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--frame-directory', type=Path, help='Existing Gemini 305 live owner cache')
    source.add_argument('--own-gemini-stream', action='store_true', help='Start the local Gemini 305 frame reader')
    args=parser.parse_args()
    STREAM_DIRECTORY=args.frame_directory
    OWN_GEMINI_STREAM=args.own_gemini_stream
    if not args.no_hardware and not args.serial:parser.error('Provide the exact wrist camera serial')
    SERIAL=args.serial or 'ExampleWrist'
    if not SERIAL.isalnum():parser.error('Camera serial must be alphanumeric')
    REFERENCE=args.reference or reference_for_camera(SERIAL)
    if REFERENCE is not None and read(REFERENCE).get('camera_serial')!=SERIAL:parser.error('Reference camera serial mismatch')
    IMPORT_SOURCE=args.import_source
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);app=App(not args.no_hardware);server.app=app
    print(f'Wrist hand-eye calibration: http://127.0.0.1:{args.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close();app.close()


if __name__=='__main__':main()
