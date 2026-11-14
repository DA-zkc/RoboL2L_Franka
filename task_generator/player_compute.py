"""A phase-local, authenticated transport for frozen Player simulation calls.

The model supplies argv only. The interpreter, imports, task, seeds, GPU and live
reservation come exclusively from the host request. The existing Player ledger
is the authority for batches; this module never changes Player records.
"""
from __future__ import annotations

import fcntl
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import threading
import time

TRANSPORT_ENV = 'TG_PLAYER_HARNESS_TRANSPORT'
_BACKEND = 'from cap_harness.cli import main; raise SystemExit(main())'
_JOB_OWNER = 'TG_PLAYER_COMPUTE_OWNER'
_MAX_BODY = 65536
_MAX_STDOUT = 1024 * 1024


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _locked(ref):
    path = Path(ref['path'])
    _require(path.is_absolute() and not path.is_symlink(), 'locked artifact path changed')
    data = path.read_bytes()
    _require(_sha(data) == ref['sha256'], 'locked artifact hash changed')
    return data


def _inside(root, value, *, file=False):
    """Reject traversal and every symlink component, including absent outputs."""
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    _require('..' not in path.parts, 'path traversal is forbidden')
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        raise ValueError('path must remain inside the assigned workspace') from None
    _require(bool(parts), 'path must name a workspace child')
    current = root
    for part in parts:
        current /= part
        _require(not current.is_symlink(), 'workspace symlink is forbidden')
    _require(path.resolve().is_relative_to(root), 'path escaped assigned workspace')
    if file:
        _require(path.is_file(), 'workspace input file is missing')
    return path


def _parse(argv):
    _require(isinstance(argv, list) and 0 < len(argv) <= 80 and
             all(isinstance(v, str) and 0 < len(v) <= 4096 and '\x00' not in v for v in argv),
             'bounded string argv required')
    _require(argv[0] in ('run', 'run-batch'), 'only run and run-batch are permitted')
    booleans = {'--flat-run-dir', '--no-videos'}
    single = {'--benchmark', '--suite', '--task-id', '--program', '--output-root',
              '--init-mode', '--workers', '--log-dir', '--results-jsonl', '--seed', '--max-steps'}
    values = {}; index = 1
    while index < len(argv):
        word = argv[index]; key, equals, value = word.partition('=')
        _require(key in booleans | single | {'--seeds'}, 'unapproved harness flag: '+key)
        _require(key not in values, 'duplicate harness flag: '+key)
        if key in booleans:
            _require(not equals, 'boolean flag must have no value')
            values[key] = True; index += 1; continue
        if key == '--seeds':
            seeds = [value] if equals else []
            index += 1
            while index < len(argv) and not argv[index].startswith('--'):
                seeds.append(argv[index]); index += 1
            _require(bool(seeds), 'seeds are required')
            values[key] = seeds; continue
        if not equals:
            index += 1
            _require(index < len(argv) and not argv[index].startswith('--'), 'missing harness flag value')
            value = argv[index]
        _require(bool(value), 'empty harness flag value')
        values[key] = value; index += 1
    return argv[0], values


def _seeds(tokens):
    result = []
    for token in tokens:
        match = re.fullmatch(r'(\d+)(?:-(\d+))?', token)
        _require(match is not None, 'invalid seed token')
        start = int(match[1]); end = int(match[2] or match[1])
        _require(0 <= start <= end <= 2147483647 and end-start < 1000, 'seed range exceeds bound')
        result.extend(range(start, end+1))
    _require(len(set(result)) == len(result), 'duplicate seeds are forbidden')
    return result


def _stop_owned(process, marker):
    """Reap the root and even setsid/reparented descendants before returning."""
    expected = (_JOB_OWNER+'='+marker).encode()
    proc = Path('/proc')
    def owned():
        found = []
        if proc.is_dir():
            for entry in proc.iterdir():
                if not entry.name.isdecimal():
                    continue
                try:
                    if expected not in (entry/'environ').read_bytes().split(b'\0'):
                        continue
                    if (entry/'stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z':
                        found.append(int(entry.name))
                except (OSError, IndexError):
                    continue
        return found
    deadline = time.monotonic() + .5
    while True:
        signum = signal.SIGTERM if time.monotonic() < deadline else signal.SIGKILL
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            pass
        for pid in owned():
            try:
                os.kill(pid, signum)
            except ProcessLookupError:
                pass
        if process.poll() is not None and not owned():
            break
        # No timeout can release a reservation while an owned simulator lives.
        time.sleep(.01)
    process.wait()


class PlayerComputeBroker:
    def __init__(self, request, environment, audit, *, program_check=None, runner=None, backend_command=None):
        # Optional seams are host-owned Python objects, never transport fields.
        self.request = json.loads(_json(request))
        self.environment = dict(environment)
        self.audit = Path(audit).resolve() / 'player-compute'
        self._program_check = program_check or self._official_check
        self._runner = runner or subprocess.Popen
        self._backend_command = backend_command
        self._lock = threading.RLock()
        self._jobs = {}
        self._active = None
        self._thread = None
        self._server = None
        self._server_thread = None
        self._process = None
        self._closed = False
        self._stream = None
        self._transport = None
        self._work_fd = None
        self.receipt = None

    def _bindings(self):
        req = self.request
        self.work = Path(req['work']).resolve()
        self.runtime = Path(req['runtime_root']).resolve()
        _require(self.work.is_dir() and self.runtime.is_dir(), 'existing work/runtime directories required')
        _require(not self.audit.is_relative_to(self.work), 'compute audit must be outside Player write scope')
        sandbox = req.get('compute_sandbox')
        _require(self._backend_command is not None or isinstance(sandbox,dict),
                 'verified Player GPU sandbox binding required')
        if sandbox is not None:
            _require(isinstance(sandbox,dict) and type(sandbox.get('egl_device_id')) is int and sandbox['egl_device_id'] >= 0,
                     'verified sandbox EGL device index required')
            if self._backend_command is None or 'cuda_visible_devices' in sandbox:
                cuda=sandbox.get('cuda_visible_devices')
                uuid=sandbox.get('gpu_uuid') if cuda is None else cuda
                _require(isinstance(uuid,str) and
                         re.fullmatch(r'GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',uuid),
                         'verified sandbox GPU UUID required')
                if cuda is None:
                    _require(sandbox.get('device_scope')=='single_assigned_gpu' and
                             sandbox.get('physical_gpu')==str(req['gpu']) and
                             sandbox.get('visible_gpu_uuids')==[uuid],
                             'verified single assigned GPU namespace required')
        contract = req.get('compute_contract')
        _require(isinstance(contract, dict), 'frozen compute contract required')
        _require(set(contract) == {'benchmark','suite','task_id','dev_seeds','unseen_seeds','seed_workers'},
                 'unexpected compute contract fields')
        _require(contract['benchmark'] == 'libero-pro' and
                 isinstance(contract['suite'], str) and re.fullmatch(r'[A-Za-z0-9_-]+', contract['suite']) and
                 type(contract['task_id']) is int and contract['task_id'] >= 0,
                 'frozen LIBERO task identity required')
        _require(contract['seed_workers'] == 4, 'four frozen seed workers required')
        for name in ('dev_seeds', 'unseen_seeds'):
            seeds = contract[name]
            _require(isinstance(seeds,list) and 0 < len(seeds) <= 1000 and
                     all(type(s) is int and 0 <= s <= 2147483647 for s in seeds) and len(seeds)==len(set(seeds)),
                     'unique bounded integer seeds required')
        _require(not set(contract['dev_seeds']) & set(contract['unseen_seeds']), 'seed sets must be disjoint')
        _require(str(req['gpu']) in {str(i) for i in range(1, 8)}, 'assigned GPU must be 1 through 7')
        admission = req.get('resource_admission'); reservation = req.get('resource_reservation')
        _require(isinstance(admission,dict) and isinstance(reservation,dict), 'live phase admission and reservation required')
        _require(admission.get('phase') in ('baseline','guided') and admission.get('seed_workers') == 4,
                 'Player phase with four workers required')
        resources = admission['resources']
        _require(resources.get('gpu') == str(req['gpu']) and resources.get('gpu_scenes') == 4 and
                 resources.get('scenes') == 5, 'four-scene GPU reservation required')
        self.descriptors = (req['owner_fd'],reservation['fd'])
        for descriptor in self.descriptors:
            _require(type(descriptor) is int and descriptor >= 0, 'valid inherited ownership descriptors required')
            os.fstat(descriptor)
        path = Path(reservation['path'])
        _require(not path.is_symlink() and path.resolve().parent == Path(admission['budget']['directory']).resolve(),
                 'reservation escaped shared budget')
        actual = os.fstat(reservation['fd']); expected = path.stat()
        _require((actual.st_dev,actual.st_ino)==(expected.st_dev,expected.st_ino), 'reservation descriptor changed')
        _require(json.loads(path.read_text())['resources']==resources, 'reservation resource binding changed')
        _locked(req['registry'])
        binding = req.get('import_binding')
        _require(isinstance(binding,dict), 'frozen native import binding required')
        self.python = str(self.runtime/'.venv-libero/bin/python')
        _require(binding.get('python') == self.python, 'compute interpreter differs from native import binding')
        main = binding['main']
        for ref in [main.get('manifest'), *main['files'].values(), *binding['imports'].values()]:
            if ref is not None:
                _locked(ref)
        # Hash the immutable bindings; never expose a bearer token or environment.
        self.binding_hash = _sha(_json(dict(contract=contract,gpu=str(req['gpu']),registry=req['registry'],
            import_binding=binding,admission=admission,reservation_path=str(path.resolve()),work=str(self.work),
            compute_sandbox=sandbox)).encode())

    def _backend_environment(self, marker):
        # Credential names are dropped regardless of provider. Transport cannot recurse.
        denied = re.compile(r'(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|AUTH|COOKIE|SESSION)', re.I)
        env = {key:value for key,value in self.environment.items()
               if not denied.search(key) and key != TRANSPORT_ENV and not key.startswith('RATS_ISAAC_')}
        req = self.request; binding = req['import_binding']
        for key in ('PYTHONHOME','PYTHONSTARTUP','PYTHONINSPECT'):
            env.pop(key,None)
        egl = req['compute_sandbox']['egl_device_id'] if req.get('compute_sandbox') is not None else req['gpu']
        cuda = (req.get('compute_sandbox') or {}).get('cuda_visible_devices',str(req['gpu']))
        if cuda is None:env.pop('CUDA_VISIBLE_DEVICES',None)
        else:env['CUDA_VISIBLE_DEVICES']=cuda
        env.update(MUJOCO_EGL_DEVICE_ID=str(egl),
            LIBERO_CONFIG_PATH=str(self.runtime/'.libero'),TG_BUNDLE_REGISTRY=req['registry']['path'],
            MUJOCO_GL='egl',PYOPENGL_PLATFORM='egl',EGL_PLATFORM='device',TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD='1',
            PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',
            PYTHONPATH=os.pathsep.join((binding['code_root'],binding['main']['root'],str(self.runtime/'src'))),
            PATH=str(self.runtime/'.venv-libero/bin')+':'+env.get('PATH',''),
            OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
            TG_NATIVE_SCENE_BUDGET=_json(req['resource_admission']['budget']),
            TG_TRAINING_RESOURCE_ADMISSION=_json(req['resource_admission']))
        env[_JOB_OWNER] = marker
        # The phase owner marker survives alongside the per-job cleanup marker.
        if 'TG_TRAINING_PROCESS_OWNER' in self.environment:
            env['TG_TRAINING_PROCESS_OWNER'] = self.environment['TG_TRAINING_PROCESS_OWNER']
        return env

    def _official_check(self, path, benchmark):
        # Model tools cannot write these roots. Recheck their content before
        # importing the official validator in the host process.
        if self._backend_command is None:
            isolation=json.loads((self.runtime/'isolation-manifest.json').read_text())
            for relative,sha in isolation['source_hashes'].items():
                _locked(dict(path=str(self.runtime/relative),sha256=sha))
            _locked(isolation['harness_launcher'])
            from runtime_plugins.freeze_code import verify_code
            verify_code(self.request['import_binding']['code_root'])
        source = ('from player.lint import lint_file; import sys; '
                  'r=lint_file(sys.argv[1],sys.argv[2],sys.argv[3]); '
                  'sys.exit(0 if r.ok and r.rules_source=="aspire-runtime" else 1)')
        result = subprocess.run([self.python,'-c',source,str(path),str(self.runtime),benchmark],
            cwd=self.runtime,env=self._backend_environment('validator'),stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=60,pass_fds=self.descriptors)
        _require(result.returncode == 0, 'official runtime AST validator refused program or is unavailable')

    def _read_player_events(self, task):
        # The host has the native .pth, while Player belongs to the separately
        # locked main root. Read through the same bound environment used by the
        # official validator instead of importing Player into the host process.
        marker='TG_PLAYER_LEDGER_'+secrets.token_hex(16)+':'
        source=('from pathlib import Path; from player.journal import Ledger; '
                'import json,sys; print('+repr(marker)+'+json.dumps(Ledger(Path(sys.argv[1]),{}).read()))')
        try:
            result=subprocess.run([self.python,'-c',source,str(task)],cwd=self.runtime,
                env=self._backend_environment('ledger-reader'),stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=60,
                pass_fds=self.descriptors)
        except subprocess.TimeoutExpired:
            raise ValueError('official Player ledger reader timed out') from None
        _require(result.returncode==0,'official Player ledger reader unavailable or ledger invalid')
        rows=[line[len(marker):] for line in result.stdout.splitlines() if line.startswith(marker)]
        _require(len(rows)==1,'official Player ledger reader result missing or ambiguous')
        events=json.loads(rows[0])
        _require(isinstance(events,list),'official Player ledger must contain an event list')
        return events

    def start(self):
        with self._lock:
            if self._transport is not None:
                _require(not self._closed, 'compute transport is closed')
                return dict(self._transport)
            _require(not self._closed, 'compute transport is closed')
            self._bindings()
            self.audit.mkdir(parents=True,exist_ok=True,mode=0o700)
            os.chmod(self.audit,0o700)
            self._stream = (self.audit/'transport.lock').open('a+')
            try:
                fcntl.flock(self._stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
                (self.audit/'jobs').mkdir(exist_ok=True,mode=0o700)
                for path in (self.audit/'jobs').glob('*.json'):
                    record = json.loads(path.read_text())
                    _require(record.get('binding_hash') == self.binding_hash, 'persisted job binding changed')
                    _require(record.get('state') not in ('running','pending'),
                             'unresolved prior compute job requires explicit reconciliation')
                    self._jobs[record['id']] = record
                self._work_fd = os.open(self.work,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                token = secrets.token_urlsafe(32)
                broker = self
                class Handler(BaseHTTPRequestHandler):
                    def log_message(self, *args):
                        pass
                    def setup(self):
                        super().setup(); self.connection.settimeout(5)
                    def do_POST(self):
                        try:
                            _require(self.path == '/v1/jobs', 'unknown transport endpoint')
                            _require(hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+token),
                                     'transport authentication failed')
                            length = self.headers.get('Content-Length','')
                            _require(length.isdecimal() and 0 < int(length) <= _MAX_BODY, 'bounded JSON body required')
                            raw = self.rfile.read(int(length))
                            _require(len(raw) == int(length), 'incomplete JSON body')
                            data = json.loads(raw)
                            _require(isinstance(data,dict), 'JSON object required')
                            if set(data) == {'id','argv'}:
                                result = broker.submit(data['id'],data['argv'])
                            elif set(data) == {'id'}:
                                result = broker.status(data['id'])
                            elif set(data) == {'id','cancel'} and data['cancel'] is True:
                                result = broker.cancel(data['id'])
                            else:
                                raise ValueError('only submission ID and harness argv are accepted')
                            body = _json(result).encode(); self.send_response(200)
                        except (ValueError,KeyError,TypeError,OSError):
                            # No private path, token, environment or provider failure leaks.
                            body = b'{"error":"compute request refused"}'; self.send_response(400)
                        self.send_header('Content-Type','application/json')
                        self.send_header('Content-Length',str(len(body)))
                        self.end_headers(); self.wfile.write(body)
                self._server = HTTPServer(('127.0.0.1',0), Handler)
                self._server_thread = threading.Thread(target=self._server.serve_forever,
                    kwargs={'poll_interval':.1},daemon=True)
                self._server_thread.start()
                self._transport = {TRANSPORT_ENV:_json({'url':'http://127.0.0.1:'+str(self._server.server_port)+'/v1/jobs','token':token})}
                self.receipt = dict(schema_version='player_compute_transport_v1',binding_hash=self.binding_hash,
                    audit=str(self.audit),gpu=str(self.request['gpu']),compute_contract=self.request['compute_contract'],
                    phase=self.request['resource_admission']['phase'],backend_python=self.python,
                    compute_sandbox=self.request.get('compute_sandbox'))
                return dict(self._transport)
            except BaseException:
                self._stream.close(); self._stream = None
                if self._work_fd is not None:
                    os.close(self._work_fd); self._work_fd = None
                raise

    def _validate(self, argv):
        command, values = _parse(argv); contract = self.request['compute_contract']
        if '--max-steps' in values:
            value=values['--max-steps']
            _require(re.fullmatch(r'[0-9]+',value) is not None and 1<=int(value)<=1000,
                     'step limit must be an integer from1 through1000')
        for flag,key in (('--benchmark','benchmark'),('--suite','suite'),('--task-id','task_id')):
            _require(values.get(flag) == str(contract[key]), 'harness task differs from frozen contract')
        _require(values.get('--init-mode') == 'seeded' and values.get('--flat-run-dir') is True,
                 'official seeded flat output layout required')
        program = _inside(self.work,values.get('--program',''),file=True)
        data = program.read_bytes(); _require(len(data) <= _MAX_BODY, 'program exceeds size bound')
        program_hash = _sha(data)
        # Derive task directory from the submitted program and frozen task suffix.
        if program.name == 'fix_code.py':
            task = program.parent
        else:
            _require(program.parent.name == 'code', 'program must use the Player task code directory')
            task = program.parent.parent
        _require(task.parts[-3:] == (contract['benchmark'],contract['suite'],'task_'+str(contract['task_id'])),
                 'program directory differs from assigned task')
        execution_key = None
        output_flags = ['--output-root']
        if command == 'run-batch':
            _require('--seed' not in values, 'batch cannot specify a single seed')
            seeds = _seeds(values.get('--seeds',[]))
            _require(seeds in [sorted(contract['dev_seeds']),sorted(contract['unseen_seeds'])],
                     'batch must use exactly one frozen seed set')
            _require(values.get('--workers') == str(min(4,len(seeds))), 'workers differ from frozen capacity')
            output_flags += ['--log-dir','--results-jsonl']
            events = self._read_player_events(task)
            # Only the last open run can own this launch. A finished or replaced
            # run may be retrieved by its existing submission ID, never relaunched.
            run = next((event for event in reversed(events) if event['kind'] in ('run','run_end')), None)
            _require(run is not None and run['kind'] == 'run', 'batch requires an open Player ledger run')
            execution_key = run['hash']
            record = run['data']
            _require(record.get('command') == [str(self.runtime/'.venv-libero/bin/cap-harness'),*argv],
                     'batch argv differs from Player ledger command')
            _require(record.get('program') == dict(path=program.relative_to(task).as_posix(),sha256=program_hash),
                     'program differs from Player ledger hash')
            _require(record.get('seeds') == seeds and record.get('worker_contract',{}).get('configured') == 4 and
                     record.get('worker_contract',{}).get('effective') == min(4,len(seeds)),
                     'ledger seed/worker binding changed')
            _require(record.get('phase') == ('unseen' if run['version']=='unseen' else 'sweep'),
                     'ledger run phase changed')
            expected_seeds = contract['unseen_seeds'] if run['version']=='unseen' else contract['dev_seeds']
            _require(seeds == sorted(expected_seeds), 'ledger phase uses the wrong seed set')
            for flag,key in (('--output-root','output_root'),('--log-dir','log_dir'),('--results-jsonl','results_jsonl')):
                _require(_inside(self.work, values.get(flag,'')) == _inside(self.work,task/record.get(key,'')),
                         'output path differs from Player ledger')
        else:
            _require(not set(values) & {'--workers','--seeds','--log-dir','--results-jsonl'}, 'probe has batch flags')
            _require(program.parent == task/'code' and re.fullmatch(r'probe_[A-Za-z0-9_.-]+\.py',program.name),
                     'probe must use code/probe_<slug>.py')
            _require(values.get('--seed') in {str(s) for s in contract['dev_seeds']}, 'probe seed must be development-only')
            _require(values.get('--no-videos') is True, 'official probe disables videos')
            _require(_inside(self.work,values.get('--output-root','')) == task/'debug/explore', 'probe output differs from official layout')
            snapshot = task/'debug/explore/programs'/(program_hash[:12]+'_'+program.name)
            _require(snapshot.exists(), 'probe requires an existing saved program snapshot')
            _require(_inside(self.work,snapshot,file=True).read_bytes() == data, 'probe snapshot hash changed')
        for flag in output_flags:
            path = _inside(self.work,values.get(flag,''))
            _require(path.is_relative_to(task), 'output escaped assigned task workspace')
            # Native code can write below an existing directory, so inspect all
            # existing descendants as well as the supplied path components.
            if path.is_dir():
                _require(not any(child.is_symlink() for child in path.rglob('*')), 'output contains a symlink')
        return data, program_hash, values, execution_key

    def _persist(self, record):
        path = self.audit/'jobs'/(record['id']+'.json')
        temp = path.with_suffix('.tmp')
        fd = os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as output:
            output.write(_json(record)); output.flush(); os.fsync(output.fileno())
        temp.replace(path)
        directory = os.open(path.parent,os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def submit(self, job_id, argv):
        _require(isinstance(job_id,str) and re.fullmatch(r'[0-9a-f]{32}',job_id), '32-character submission ID required')
        fingerprint = _sha(_json(argv).encode())
        with self._lock:
            _require(self._transport is not None and not self._closed, 'compute transport is not active')
            if job_id in self._jobs:
                _require(self._jobs[job_id]['argv_hash'] == fingerprint, 'submission ID was already used for different argv')
                return self.status(job_id)
            _require(self._active is None, 'Player compute phase is busy')
            self._bindings()
            data, program_hash, values, execution_key = self._validate(argv)
            _require(execution_key is None or not any(job.get('execution_key') == execution_key for job in self._jobs.values()),
                     'Player ledger run was already submitted')
            # A private immutable copy closes program edits between validation
            # and simulator startup. Never run a mutable model-owned source file.
            program = self.audit/(job_id+'.py')
            fd = os.open(program,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            try:
                with os.fdopen(fd,'wb') as output:
                    output.write(data); output.flush(); os.fsync(output.fileno())
                self._program_check(program,self.request['compute_contract']['benchmark'])
            except BaseException:
                program.unlink(missing_ok=True)
                raise
            record = dict(id=job_id,state='pending',binding_hash=self.binding_hash,argv_hash=fingerprint,
                          program_sha256=program_hash,execution_key=execution_key,marker=secrets.token_hex(24),returncode=None)
            self._persist(record); self._jobs[job_id] = record; self._active = job_id
            self._thread = threading.Thread(target=self._execute,args=(record,list(argv),program),daemon=True)
            self._thread.start()
            return self.status(job_id)

    def status(self, job_id):
        _require(isinstance(job_id,str) and re.fullmatch(r'[0-9a-f]{32}',job_id), 'invalid submission ID')
        with self._lock:
            _require(job_id in self._jobs, 'unknown submission ID')
            record = self._jobs[job_id]
            public = {key:record[key] for key in ('id','state','returncode')}
            if record['state'] not in ('pending','running'):
                path = self.audit/(job_id+'.stdout')
                if path.exists():
                    with path.open('rb') as output:
                        output.seek(max(0,path.stat().st_size-_MAX_STDOUT))
                        public['stdout'] = output.read(_MAX_STDOUT).decode('utf-8',errors='replace')
                else:
                    public['stdout'] = ''
            return public

    def _execute(self, record, argv, program):
        process = None
        snapshot_fd = None
        try:
            with self._lock:
                if self._closed or record.get('cancel_requested'):
                    record.update(state='cancelled',returncode=1); return
                # The wrapper binds the read-only snapshot AT the original program
                # pathname, and exposes only this workspace as writable. Native
                # artifact bytes and argv paths remain unchanged.
                _, _, values, _ = self._validate(argv)
                snapshot_fd = os.open(program,os.O_RDONLY|os.O_NOFOLLOW)
                native = [self.python,'-c',_BACKEND,*argv]
                builder = self._backend_command
                if builder is None:
                    from .player_gpu_sandbox import backend_command as builder
                command, descriptors = builder(self.request,list(native),values['--program'],
                    self._work_fd,snapshot_fd,self.descriptors)
                _require(isinstance(command,list) and command[-len(native):] == native,
                         'GPU sandbox must preserve the pinned native command')
                descriptors = tuple(descriptors)
                required = set(self.descriptors)|{self._work_fd,snapshot_fd}
                _require(set(descriptors) == required, 'GPU sandbox must preserve only the owned descriptors')
                log = self.audit/(record['id']+'.stdout')
                fd = os.open(log,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,'wb') as output:
                    process = self._runner(command,cwd=self.runtime,
                        env=self._backend_environment(record['marker']),stdin=subprocess.DEVNULL,stdout=output,
                        stderr=subprocess.STDOUT,start_new_session=True,pass_fds=tuple(descriptors))
                self._process = process
                record.update(state='running',pid=process.pid)
                self._persist(record)
            code = process.wait()
            # A successful parent may leave separate-session simulator children.
            _stop_owned(process,record['marker'])
            with self._lock:
                record.update(state='cancelled' if self._closed or record.get('cancel_requested') else 'completed',returncode=code)
        except BaseException as exc:
            if process is not None:
                _stop_owned(process,record['marker'])
            with self._lock:
                record.update(state='cancelled' if self._closed or record.get('cancel_requested') else 'failed',returncode=127,
                              failure_type=type(exc).__name__,failure=str(exc)[:2048])
        finally:
            if snapshot_fd is not None:
                os.close(snapshot_fd)
            with self._lock:
                self._persist(record); self._process = None; self._active = None

    def cancel(self, job_id):
        # The acknowledgement is synchronous: no client can return from a
        # timeout while this job's simulator descendants are still running.
        with self._lock:
            result = self.status(job_id)
            if result['state'] not in ('pending','running'):
                return result
            record = self._jobs[job_id]
            record['cancel_requested'] = True
            self._persist(record)
            process = self._process if self._active == job_id else None
            thread = self._thread
        if process is not None:
            _stop_owned(process,record['marker'])
        if thread is not None:
            thread.join()
        return self.status(job_id)

    def close(self):
        with self._lock:
            self._closed = True
            process = self._process
            record = self._jobs.get(self._active)
        if self._server is not None:
            self._server.shutdown(); self._server.server_close()
            self._server_thread.join()
            self._server = None
        if process is not None:
            _stop_owned(process,record['marker'])
        if self._thread is not None:
            self._thread.join()
        if self._stream is not None:
            self._stream.close(); self._stream = None
        if self._work_fd is not None:
            os.close(self._work_fd); self._work_fd = None

    def __enter__(self):
        self.start(); return self

    def __exit__(self, *unused):
        self.close()
