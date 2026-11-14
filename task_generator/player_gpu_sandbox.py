"""Minimal host-owned filesystem/device scope for native Player simulations."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess


def locked(ref):
    path=Path(ref['path'])
    if not path.is_absolute() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=ref['sha256']:
        raise ValueError('GPU executor/artifact identity changed')
    return path


def validate_read_path(value):
    path=Path(value)
    if not path.is_absolute() or '..' in path.parts or len(path.parts)<4:
        raise ValueError('GPU backend requires narrow absolute read paths')
    return str(path)


def _base(sandbox):
    command=[str(locked(sandbox['executor'])),'--die-with-parent','--new-session','--unshare-pid','--cap-drop','ALL',
             '--ro-bind','/usr','/usr','--symlink','usr/bin','/bin','--symlink','usr/lib','/lib',
             '--symlink','usr/lib64','/lib64','--dir','/etc','--tmpfs','/tmp','--proc','/proc','--dev','/dev','--dir','/dev/dri']
    for value in ('/etc/ld.so.cache','/etc/glvnd','/sys/devices','/sys/bus/pci','/sys/class/drm',
                  '/sys/module/nvidia','/sys/module/nvidia_drm','/proc/driver/nvidia'):
        if Path(value).exists():command+=['--ro-bind',value,value]
    for value in sandbox['read_paths']:
        validate_read_path(value)
        command+=['--ro-bind',value,value]
    for value in sandbox['devices']:
        if not re.fullmatch(r'/dev/(?:nvidia[1-7]|nvidiactl|nvidia-uvm(?:-tools)?|nvidia-modeset|dri/(?:card\d+|renderD\d+))',value):
            raise ValueError('unapproved GPU device node')
        command+=['--dev-bind',value,value]
    return command


def backend_command(request,native_argv,original_program,work_fd,snapshot_fd,inherited_fds):
    command=_base(request['compute_sandbox'])
    command+=['--bind-fd',str(work_fd),request['work'],'--ro-bind-fd',str(snapshot_fd),original_program,
              '--sync-fd',str(inherited_fds[-1]),'--chdir',request['runtime_root'],'--',*native_argv]
    return command,(*inherited_fds,work_fd,snapshot_fd)


# Executed inside the SAME minimal GPU namespace used by actual simulation.
_EGL_PROBE=r'''
import ctypes as c,json,subprocess,os
lib=c.CDLL('libEGL.so.1');lib.eglGetProcAddress.restype=c.c_void_p
query=c.CFUNCTYPE(c.c_uint,c.c_int,c.POINTER(c.c_void_p),c.POINTER(c.c_int))(lib.eglGetProcAddress(b'eglQueryDevicesEXT'))
string=c.CFUNCTYPE(c.c_char_p,c.c_void_p,c.c_int)(lib.eglGetProcAddress(b'eglQueryDeviceStringEXT'))
devices=(c.c_void_p*64)();count=c.c_int();assert query(64,devices,c.byref(count))
rows=[]
for i in range(count.value):
 value=string(devices[i],0x3233)
 rows.append(dict(egl_index=i,drm_device=value.decode() if value else None))
print(json.dumps(dict(devices=rows,gpu0_node_visible=os.path.exists('/dev/nvidia0'),
 gpu=subprocess.check_output(['nvidia-smi','-i',os.environ['TG_ASSIGNED_GPU_UUID'],'--query-gpu=uuid,pci.bus_id','--format=csv,noheader'],text=True).strip(),visible_gpu_uuids=subprocess.check_output(['nvidia-smi','--query-gpu=uuid','--format=csv,noheader'],text=True).strip().splitlines())))
'''


def interpreter_dependencies(value):
    path=Path(value);result=[]
    for _ in range(32):
        if not str(path).startswith('/usr/'):result.append(str(path.parent))
        if not path.is_symlink():return result
        target=path.readlink();path=target if target.is_absolute() else path.parent/target
    raise ValueError('interpreter symlink cycle')


def prepare(request):
    """Derive dependencies only from runtime and frozen host artifacts, never argv."""
    runtime=Path(request['runtime_root']);iso=json.loads((runtime/'isolation-manifest.json').read_text())
    executor=iso.get('compute_executor')
    if executor is None:raise ValueError('runtime has no pinned GPU executor')
    locked(executor)
    gpu=str(request['gpu'])
    if gpu not in {str(i) for i in range(1,8)}:raise ValueError('reserved or unsupported Player GPU')
    row=subprocess.check_output(['nvidia-smi','-i',gpu,'--query-gpu=uuid,pci.bus_id','--format=csv,noheader'],text=True).strip()
    uuid,pci=[v.strip() for v in row.split(',')]
    pci=pci.lower()[-12:]
    devices=['/dev/nvidia'+gpu]
    devices += [p for p in ('/dev/nvidiactl','/dev/nvidia-uvm','/dev/nvidia-uvm-tools','/dev/nvidia-modeset') if Path(p).exists()]
    cards=[]
    for path in Path('/sys/class/drm').iterdir():
        if not re.fullmatch(r'(card\d+|renderD\d+)',path.name):continue
        try:slot=(path/'device').resolve().name.lower()
        except OSError:continue
        if slot==pci:
            node='/dev/dri/'+path.name
            if Path(node).exists():devices.append(node)
            if path.name.startswith('card'):cards.append(node)
    if len(cards)!=1:raise ValueError('cannot uniquely bind assigned GPU DRM identity')
    binding=request['import_binding']
    reads={str(runtime),binding['code_root'],str(Path(request['registry']['path']).parent)}
    reads.update(iso.get('compute_read_paths',[]))
    reads.update(interpreter_dependencies(runtime/'.venv-libero/bin/python'))
    for name in ('player','acv','tools'):reads.add(str(Path(binding['main']['root'])/name))
    # Native descriptors bind additional source artifacts by content hash. Mount
    # those individual files; do not grant the campaign/artifact-root directory.
    registry=json.loads(locked(request['registry']).read_text())
    seen=set()
    def visit(value):
        if isinstance(value,dict):
            if isinstance(value.get('path'),str) and value['path'].startswith('/') and 'sha256' in value:
                path=locked(value);reads.add(str(path))
                if path.suffix=='.json' and str(path) not in seen:
                    seen.add(str(path));visit(json.loads(path.read_text()))
            for item in value.values():visit(item)
        elif isinstance(value,list):
            for item in value:visit(item)
    parent=Path(request['registry']['path']).parent
    for suite in registry['suites']:
        if suite.get('native_task_path'):visit(json.loads((parent/suite['native_task_path']).read_text()))
    # Remove redundant descendants but retain alias paths needed by .pth files.
    ordered=sorted(reads,key=lambda p:(len(Path(p).parts),p));reads=[]
    for path in ordered:
        validate_read_path(path)
        if not any(Path(path).is_relative_to(Path(p)) for p in reads):reads.append(path)
    sandbox=dict(executor=executor,read_paths=reads,devices=devices,cuda_visible_devices=None,gpu_uuid=uuid,physical_gpu=gpu,pci_bus_id=pci,device_scope='single_assigned_gpu')
    probe_env=dict(os.environ,TG_ASSIGNED_GPU_UUID=uuid);probe_env.pop('CUDA_VISIBLE_DEVICES',None)
    result=subprocess.run([*_base(sandbox),'--','/usr/bin/python3','-S','-c',_EGL_PROBE],
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=30,
                          env=probe_env)
    if result.returncode:raise ValueError('GPU namespace probe failed: '+result.stderr[-1500:])
    observed=json.loads(result.stdout)
    matches=[d['egl_index'] for d in observed['devices'] if d['drm_device']==cards[0]]
    if (len(matches)!=1 or observed['gpu0_node_visible'] or not observed['gpu'].startswith(uuid+',') or
            observed['visible_gpu_uuids']!=[uuid]):
        raise ValueError('GPU namespace identity mismatch')
    sandbox['visible_gpu_uuids']=observed['visible_gpu_uuids']
    sandbox['egl_device_id']=matches[0]
    return sandbox
