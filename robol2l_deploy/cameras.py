"""Persistent RGB-D owners, bounded latest-frame cache and explicit rectification."""
from dataclasses import dataclass
import threading
import time
import cv2
import numpy as np

class RejectedCameraFrame(ValueError):
    """A complete frame was read but must not be used; keep draining the stream."""
    def __init__(self, code, diagnostics):
        super().__init__(code)
        self.code=code;self.diagnostics=diagnostics


class CameraUnavailable(RuntimeError):
    code='camera_stream_unavailable'
    def __init__(self,camera,reason,diagnostics=None):
        # Only known internal reasons are exposed, never arbitrary vendor stderr.
        super().__init__(self.code)
        self.camera=camera;self.reason=reason;self.diagnostics=diagnostics or {}

    def details(self):
        return dict(camera=self.camera,reason=self.reason,diagnostics=self.diagnostics)

@dataclass(frozen=True)
class Frame:
    rgb: np.ndarray
    depth_m: np.ndarray
    metadata: dict
    monotonic_s: float


def rectify(frame):
    m=frame.metadata
    k=np.array([[m['fx'],0,m['ppx']],[0,m['fy'],m['ppy']],[0,0,1.]])
    coeff=np.asarray(m.get('coeffs', [0]*5))
    if not np.all(np.isfinite(coeff)): raise ValueError('invalid_distortion')
    if np.any(coeff):
        if m['model'] not in ('distortion.brown_conrady','distortion.modified_brown_conrady'):
            raise ValueError('unsupported_distortion_model')
        size=(frame.rgb.shape[1],frame.rgb.shape[0])
        x,y=cv2.initUndistortRectifyMap(k,coeff,None,k,size,cv2.CV_32FC1)
        rgb=cv2.remap(frame.rgb,x,y,cv2.INTER_LINEAR)
        depth=cv2.remap(frame.depth_m,x,y,cv2.INTER_NEAREST)
    else: rgb=frame.rgb.copy();depth=frame.depth_m.copy()
    return rgb,depth,k

class CameraOwner:
    def __init__(self, source, *, name='camera', rejection_grace_s=2.):
        self.source=source; self.condition=threading.Condition();self.frame=None;self.error=None
        self.stop=threading.Event();self.thread=None
        self.name=name;self.rejection_grace_s=rejection_grace_s
    def start(self):
        with self.condition:
            if self.thread: return
            self.thread=threading.Thread(target=self._run,daemon=True);self.thread.start()
    def _run(self):
        try:
            self.source.open()
            rejected_since=None
            while not self.stop.is_set():
                try:
                    frame=self.source.read()
                except RejectedCameraFrame as error:
                    now=time.monotonic()
                    if rejected_since is None:rejected_since=now
                    with self.condition:
                        self.frame=None
                        if now-rejected_since>=self.rejection_grace_s:
                            self.error=CameraUnavailable(self.name,error.code,error.diagnostics)
                        self.condition.notify_all()
                    continue
                rejected_since=None
                with self.condition:
                    self.frame=frame;self.error=None;self.condition.notify_all()
        except Exception as error:
            detail={'error_type':type(error).__name__}
            # Keep the diagnostic actionable without exposing arbitrary SDK output.
            if type(error) is ValueError and str(error) in (
                    'invalid_stream_header','invalid_stream_lengths','invalid_jpeg','camera_serial_mismatch',
                    'invalid_color_dimensions','depth_not_aligned','invalid_depth_scale','rgbd_timestamp_skew'):
                detail['source_error']=str(error)
            with self.condition:
                self.frame=None;self.error=CameraUnavailable(self.name,'camera_acquisition_failed',detail);self.condition.notify_all()
        finally: self.source.close()
    def latest(self, *, after=0, timeout=20.):
        self.start(); deadline=None if timeout is None else time.monotonic()+timeout
        with self.condition:
            while True:
                if self.error: raise self.error
                if self.stop.is_set():raise RuntimeError('camera_closed')
                max_age=getattr(self.source,'max_frame_age_s',float('inf'))
                if self.frame and self.frame.monotonic_s>after and 0<=time.monotonic()-self.frame.monotonic_s<=max_age:
                    return self.frame
                remaining=None if deadline is None else deadline-time.monotonic()
                if remaining is not None and remaining<=0: raise CameraUnavailable(self.name,'camera_frame_timeout')
                self.condition.wait(remaining)
    def close(self):
        self.stop.set()
        with self.condition:self.condition.notify_all()
        if self.thread: self.thread.join(18)
        if self.thread and self.thread.is_alive(): raise RuntimeError('camera_owner_did_not_stop')
