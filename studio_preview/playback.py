"""Serve a browser-compatible derivative of a finalized recording, outside the run archive."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Lock

_encode = Lock()


def recordings(node):
    if isinstance(node, dict):
        videos = node.get('videos')
        if isinstance(videos, dict):
            for clip in videos.values():
                if isinstance(clip, dict) and clip.get('written') is True:
                    yield clip
        for child in node.values():
            if isinstance(child, (dict, list)):
                yield from recordings(child)
    elif isinstance(node, list):
        for child in node:
            yield from recordings(child)


def playback_file(root, rid, name):
    if not re.fullmatch('[a-zA-Z0-9_-]{1,96}',rid) or not re.fullmatch(r'camera-[A-Za-z0-9_-]+\.mp4',name):
        raise ValueError('invalid_recording')
    root=Path(root).resolve()
    folder=root/rid
    src=folder/name
    if folder.is_symlink() or src.is_symlink() or not src.is_file():
        raise ValueError('recording_missing')
    record_path=folder/'experiment.json'
    if record_path.is_symlink(): raise ValueError('invalid_record')
    record=json.loads(record_path.read_text())
    frames=next((v.get('frames') for v in recordings(record) if v.get('file')==name),None)
    if record.get('session_id')!=rid or type(frames) is not int or frames<1:
        raise ValueError('no_final_recording_receipt')
    stamp=src.stat()
    cache=root.parent/'.studio-video-cache'
    cache.mkdir(exist_ok=True,mode=0o700)
    key=hashlib.sha256(f'{src}:{stamp.st_ino}:{stamp.st_mtime_ns}:{stamp.st_size}:{frames}'.encode()).hexdigest()
    dest=cache/(key+'.mp4')
    with _encode:
        if not dest.is_file():
            with tempfile.NamedTemporaryFile(suffix='.mp4',dir=cache) as tmp:
                subprocess.run(['nice','-n','10','ffmpeg','-nostdin','-v','error','-y','-threads','1','-i',str(src),'-map','0:v:0','-an','-c:v','libx264','-threads','1','-preset','veryfast','-crf','19','-pix_fmt','yuv420p','-g','20','-movflags','+faststart',tmp.name],check=True,timeout=600)
                info=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=codec_name,nb_frames','-of','json',tmp.name],timeout=10))['streams'][0]
                if info['codec_name']!='h264' or int(info['nb_frames'])!=frames or src.stat().st_mtime_ns!=stamp.st_mtime_ns:
                    raise ValueError('recording_verification_failed')
                # Keep NamedTemporaryFile cleanup and publish atomically on this filesystem.
                import os
                os.link(tmp.name,dest)
    return dest


def serve(handler,path):
    size=path.stat().st_size
    start,end=0,size-1
    header=handler.headers.get('Range')
    if header:
        m=re.fullmatch(r'bytes=(\d*)-(\d*)',header)
        if not m or not any(m.groups()): start=size
        elif m[1]:
            start=int(m[1])
            if m[2]: end=min(end,int(m[2]))
        else: start=max(0,size-int(m[2]))
        if start>end:
            handler.send_response(416);handler.send_header('Content-Range',f'bytes */{size}');handler.end_headers();return
    handler.send_response(206 if header else 200)
    handler.send_header('Content-Type','video/mp4')
    handler.send_header('Content-Length',str(end-start+1))
    handler.send_header('Accept-Ranges','bytes')
    handler.send_header('Cache-Control','no-store')
    if header:handler.send_header('Content-Range',f'bytes {start}-{end}/{size}')
    handler.end_headers()
    with path.open('rb') as f:
        f.seek(start);left=end-start+1
        while left:
            chunk=f.read(min(left,262144))
            if not chunk:break
            try:handler.wfile.write(chunk)
            except (BrokenPipeError,ConnectionResetError):break
            left-=len(chunk)
