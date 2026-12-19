"""Vendor SDK implementations behind the persistent camera owner."""
import json
import subprocess
import time
import select
import os
import tempfile
from pathlib import Path
import numpy as np
import cv2
from robol2l_deploy.cameras import Frame, RejectedCameraFrame

class RealSenseSource:
    def __init__(self,serial): self.serial=serial;self.pipe=None
    def open(self):
        from robol2l_deploy.common.realsense import _realsense
        self.rs=rs=_realsense();self.pipe=rs.pipeline();cfg=rs.config();cfg.enable_device(self.serial)
        cfg.enable_stream(rs.stream.color,640,480,rs.format.rgb8,30);cfg.enable_stream(rs.stream.depth,640,480,rs.format.z16,30)
        self.profile=self.pipe.start(cfg);self.align=rs.align(rs.stream.color)
    def read(self):
        # The first RSUSB pair can straddle clock synchronization. Discard bad
        # pairs, never expose them or relax the 50 ms observation requirement.
        for _ in range(15):
            frames=self.align.process(self.pipe.wait_for_frames(1000))
            color=frames.get_color_frame();depth=frames.get_depth_frame()
            if color and depth and color.get_frame_timestamp_domain()==depth.get_frame_timestamp_domain() and abs(color.timestamp-depth.timestamp)<=50:
                break
        else:raise RuntimeError('rgbd_timestamp_skew_or_missing_frames')
        k=color.profile.as_video_stream_profile().intrinsics
        scale=self.profile.get_device().first_depth_sensor().get_depth_scale()
        meta={key:getattr(k,key) for key in ('width','height','fx','fy','ppx','ppy')}
        meta.update(serial=self.profile.get_device().get_info(self.rs.camera_info.serial_number),coeffs=list(k.coeffs),model=str(k.model),
                    alignment='depth_to_color',color_timestamp_ms=color.timestamp,depth_timestamp_ms=depth.timestamp,depth_scale_m=scale,frame_id=color.frame_number,depth_frame_id=depth.frame_number,timestamp_domain=str(color.get_frame_timestamp_domain()))
        return Frame(np.asanyarray(color.get_data()).copy(),np.asanyarray(depth.get_data()).astype(float)*scale,meta,time.monotonic())
    def close(self):
        if self.pipe:self.pipe.stop();self.pipe=None

class GeminiSource:
    def __init__(self,serial,*,usb_gemini305=False,diagnostics_path=None):
        self.serial=serial;self.process=None;self.startup=True;self.errors=None
        self.usb_gemini305=usb_gemini305
        self.max_frame_age_s=.5 if usb_gemini305 else float('inf')
        self.diagnostics_path=Path(diagnostics_path) if diagnostics_path else None
        self.rejected_frames=0;self.last_rejection=None;self._last_diagnostic_s=-float('inf')
    def open(self):
        from robol2l_deploy.common.files import ROOT
        self.startup=True
        self.errors=tempfile.TemporaryFile()
        command=[str(ROOT/'native/build/franka_cap_global'),self.serial,'--stream']
        if self.usb_gemini305:command.append('--usb-gemini305')
        self.process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=self.errors,bufsize=0)
    def _read(self,count):
        data=bytearray();deadline=time.monotonic()+(15 if self.startup else 5)
        while len(data)<count:
            remaining=deadline-time.monotonic()
            if remaining<=0 or not select.select([self.process.stdout],[],[],remaining)[0]:raise TimeoutError('gemini_stream_timeout')
            part=os.read(self.process.stdout.fileno(),count-len(data))
            if not part:
                detail=os.pread(self.errors.fileno(),2000,max(0,os.fstat(self.errors.fileno()).st_size-2000)).decode(errors='replace')
                raise RuntimeError('gemini_stream_closed: '+detail[-1000:])
            data.extend(part)
        return bytes(data)
    def read(self):
        header=bytearray()
        while not header.endswith(b'\n'):
            if len(header)>100:raise ValueError('invalid_stream_header')
            header.extend(self._read(1))
        fields=header.split()
        if len(fields)!=3 or not all(x.isdigit() for x in fields):raise ValueError('invalid_stream_header')
        lengths=list(map(int,fields))
        if not all(0<n<=16_000_000 for n in lengths):raise ValueError('invalid_stream_lengths')
        self.startup=False
        meta=json.loads(self._read(lengths[0]));encoded=self._read(lengths[1]);raw=self._read(lengths[2])
        # Drain complete stale packets before spending time decoding/remapping them.
        stamp=self._capture_stamp(meta)
        bgr=cv2.imdecode(np.frombuffer(encoded,np.uint8),cv2.IMREAD_COLOR)
        if bgr is None:raise ValueError('invalid_jpeg')
        if meta['serial']!=self.serial:raise ValueError('camera_serial_mismatch')
        if bgr.shape[:2]!=(meta['height'],meta['width']):raise ValueError('invalid_color_dimensions')
        if meta.get('alignment')!='depth_to_color':raise ValueError('depth_not_aligned')
        scale=meta['depth_scale_m']
        skew=abs(meta['color_timestamp_ms']-meta['depth_timestamp_ms'])
        if not np.isfinite(scale) or scale<=0:raise ValueError('invalid_depth_scale')
        if not np.isfinite(skew) or skew>50:raise ValueError('rgbd_timestamp_skew')
        depth=np.frombuffer(raw,np.uint16).reshape(meta['height'],meta['width']).astype(float)*meta['depth_scale_m']
        if self.usb_gemini305:
            stamp=self._capture_stamp(meta)
        meta.update(rejected_frame_count=self.rejected_frames,last_frame_rejection=self.last_rejection)
        return Frame(cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB),depth,meta,stamp)
    def _capture_stamp(self,meta):
        now=time.monotonic()
        if not self.usb_gemini305:return now
        try:return capture_monotonic(meta,now)
        except RejectedCameraFrame as error:
            self.rejected_frames+=1
            self.last_rejection=dict(reason=error.code,**error.diagnostics)
            if self.diagnostics_path and now-self._last_diagnostic_s>=1.:
                self.diagnostics_path.parent.mkdir(parents=True,exist_ok=True)
                if self.diagnostics_path.exists() and self.diagnostics_path.stat().st_size>1_000_000:
                    self.diagnostics_path.replace(self.diagnostics_path.with_suffix('.previous.jsonl'))
                with self.diagnostics_path.open('a') as stream:
                    stream.write(json.dumps(dict(time_s=time.time(),serial=self.serial,
                        rejected_frames=self.rejected_frames,**self.last_rejection),allow_nan=False)+'\n')
                self._last_diagnostic_s=now
            raise
    def close(self):
        if self.process:
            self.process.terminate()
            try:self.process.wait(2)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait()
            self.process.stdout.close();self.process=None
        if self.errors:self.errors.close();self.errors=None


def capture_monotonic(meta,now):
    """Use the earlier RGB/depth exposure, never pipe reception, for freshness."""
    keys=('frame_id','depth_frame_id','global_capture_realtime_us','depth_global_capture_realtime_us',
          'host_dequeue_realtime_s','host_dequeue_monotonic_s','sdk_receive_realtime_us')
    diagnostic={k:meta[k] if isinstance(meta.get(k),(int,float)) and np.isfinite(meta[k]) else None for k in keys}
    diagnostic['read_monotonic_s']=float(now) if np.isfinite(now) else None
    def reject(code):raise RejectedCameraFrame(code,diagnostic)
    if meta.get('global_timestamp_supported') is not True or meta.get('sdk_host_clock')!='realtime':
        reject('capture_timestamp_unavailable')
    try:
        wall=float(meta['host_dequeue_realtime_s']);mono=float(meta['host_dequeue_monotonic_s'])
        color=float(meta['global_capture_realtime_us'])/1e6;depth=float(meta['depth_global_capture_realtime_us'])/1e6
    except (KeyError,ValueError,TypeError):reject('invalid_capture_timestamp')
    values=np.array([wall,mono,color,depth,now],dtype=float)
    if not np.isfinite(values).all() or min(color,depth)<=0:
        reject('invalid_capture_timestamp')
    # Subtract wall-clock values before adding monotonic time to limit cancellation.
    stamp=mono-(wall-min(color,depth))
    diagnostic.update(color_delivery_latency_ms=(wall-color)*1000,depth_delivery_latency_ms=(wall-depth)*1000,
                      dequeue_to_read_ms=(now-mono)*1000,capture_age_ms=(now-stamp)*1000,
                      rgb_depth_skew_ms=abs(color-depth)*1000)
    if abs(color-depth)>.05 or any(not 0<=wall-t<=.5 for t in (color,depth)):
        reject('capture_timestamp_skew_or_latency')
    if now-stamp<0:reject('future_capture_timestamp')
    if now-stamp>.5:reject('stale_capture_timestamp')
    meta.update(mapped_capture_monotonic_s=stamp,pairing_clock_basis='earlier_rgb_depth_global_capture_mapped_to_host_monotonic')
    return stamp


def camera_source(cfg,name):
    backend=cfg.get(name+'_backend','realsense' if name=='wrist' else 'orbbec_network')
    serial=cfg[name+'_serial']
    if backend=='realsense':return RealSenseSource(serial)
    if backend=='orbbec_network':return GeminiSource(serial)
    if backend=='orbbec_gemini305':
        from robol2l_deploy.common.files import ROOT
        return GeminiSource(serial,usb_gemini305=True,diagnostics_path=ROOT/'.robol2l/camera-diagnostics'/f'{name}.jsonl')
    raise ValueError('unsupported_camera_backend: '+backend)
