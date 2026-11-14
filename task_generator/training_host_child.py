"""Run an unchanged, hash-locked existing Codex host in a private namespace.

No model/SDK protocol is implemented here. Only process paths/environment are
adapted to the verified generated-task runtime before calling the existing host.
This file is executable by absolute path and uses only the standard library.
"""
import builtins
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types


def read_locked(ref):
    path = Path(ref['path'])
    if not path.is_absolute() or path.is_symlink():
        raise ValueError('host artifact path must be absolute and not a symlink')
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != ref['sha256']:
        raise ValueError('host artifact hash changed')
    return data


def player_transport_manifest(runtime):
    runtime=Path(runtime).resolve(strict=True)
    isolation=json.loads((runtime/'isolation-manifest.json').read_text())
    if isolation.get('harness_transport')!='player-compute-v1':
        raise ValueError('runtime has no verified Player compute transport')
    launcher=isolation.get('harness_launcher')
    if (not isinstance(launcher,dict) or not isinstance(launcher.get('path'),str) or
            Path(launcher['path']).resolve()!=runtime/'.venv-libero/bin/cap-harness'):
        raise ValueError('Player compute launcher escapes assigned runtime')
    read_locked(launcher)
    return dict(protocol='player-compute-v1',launcher=launcher)


def host_compute_module(name='player_compute'):
    if name not in ('player_compute','player_gpu_sandbox'):
        raise ValueError('unsupported host compute module')
    root=Path(__file__).resolve().parents[1]
    if not (root/'runtime-code-manifest.json').is_file():
        return importlib.import_module('task_generator.'+name)
    from runtime_plugins.freeze_code import verify_code
    manifest=verify_code(root);path=root/'task_generator'/(name+'.py')
    ref=dict(path=str(path),sha256=manifest['files']['task_generator/'+name+'.py'])
    raw=read_locked(ref)
    namespace='_robol2l_host_control_'+manifest['code_sha256']+'_'+hashlib.sha256(str(root).encode()).hexdigest()
    if namespace not in sys.modules:
        package=types.ModuleType(namespace);package.__path__=[str(root/'task_generator')]
        package.__package__=namespace;sys.modules[namespace]=package
    fullname=namespace+'.'+name
    if fullname not in sys.modules:
        module=types.ModuleType(fullname);module.__file__=str(path);module.__package__=namespace
        sys.modules[fullname]=module
        try:exec(compile(raw,str(path),'exec'),module.__dict__)
        except BaseException:sys.modules.pop(fullname,None);raise
    return sys.modules[fullname]


def execute_host(request,environment,execution,command,options,runner):
    environment.pop('TG_PLAYER_HARNESS_TRANSPORT',None)
    broker=None
    try:
        if 'compute_contract' in request:
            control=host_compute_module()
            sandbox_control=host_compute_module('player_gpu_sandbox')
            player_transport_manifest(request['runtime_root'])
            request=dict(request,compute_sandbox=sandbox_control.prepare(request))
            broker=control.PlayerComputeBroker(request,environment,request['audit'])
            control_path=Path(control.__file__)
            execution['player_compute_control']=dict(path=str(control_path),sha256=hashlib.sha256(control_path.read_bytes()).hexdigest())
            sandbox_path=Path(sandbox_control.__file__)
            execution['player_compute_sandbox']=dict(path=str(sandbox_path),sha256=hashlib.sha256(sandbox_path.read_bytes()).hexdigest())
            environment.update(broker.start())
            execution['player_compute']=broker.receipt
        options['env']=environment
        path=Path(request['audit'])/'actual-host-execution.json'
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as output:
            json.dump(execution,output,sort_keys=True,allow_nan=False)
            output.flush();os.fsync(output.fileno())
        return runner(command,**options)
    finally:
        if broker is not None:broker.close()


def provider_module(ref):
    module = types.ModuleType('_existing_training_api')
    module.__file__ = ref['path']
    exec(compile(read_locked(ref), ref['path'], 'exec'), module.__dict__)
    return module


def validate_import_inventory(binding, observed):
    if observed.get('python') != binding['python'] or observed.get('prefix') != binding['prefix']:
        raise ValueError('actual training Python/prefix differs from native runtime')
    if set(observed.get('imports', {})) != set(binding['imports']):
        raise ValueError('actual training import inventory is incomplete')
    for name, ref in binding['imports'].items():
        read_locked(ref)
        if observed['imports'][name] != ref:
            raise ValueError('actual training import origin/hash changed: ' + name)


def native_import_probe(binding, environment, audit):
    """Import only; no MjModel, reset, renderer, scene or provider call."""
    main = binding['main']
    read_locked(main['manifest'])
    for ref in main['files'].values():
        read_locked(ref)
    # Match player/entry.py's original root insertion AFTER native .pth startup.
    # The v2 registry bootstrap must already have loaded the frozen outer packages.
    source = ("import sys,json,importlib,hashlib\nfrom pathlib import Path\n"
        + "sys.path.insert(0," + repr(main['root']) + ")\n"
        + "result={'python':sys.executable,'prefix':sys.prefix,'imports':{}}\n"
        + "for name in " + repr(list(binding['imports'])) + ":\n"
        + " m=importlib.import_module(name);p=Path(m.__file__).resolve();"
          "result['imports'][name]={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}\n"
        + "print('TRAINING_IMPORT_INVENTORY '+json.dumps(result,sort_keys=True))\n")
    result = subprocess.run([binding['python'], '-c', source], env=environment,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=60, text=True,
                            cwd=str(Path(environment['LIBERO_CONFIG_PATH']).parent))
    log = audit / 'python-import-probe.log'
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as output:
        output.write(result.stdout)
    rows = [line.removeprefix('TRAINING_IMPORT_INVENTORY ') for line in result.stdout.splitlines()
            if line.startswith('TRAINING_IMPORT_INVENTORY ')]
    if result.returncode != 0 or len(rows) != 1:
        raise ValueError('native training import preflight failed; inspect private python-import-probe.log')
    observed = json.loads(rows[0]); validate_import_inventory(binding, observed)
    path = audit / 'python-import-inventory.json'
    raw = json.dumps(observed, sort_keys=True, allow_nan=False).encode()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as output:
        output.write(raw); output.flush(); os.fsync(output.fileno())
    return dict(path=str(path), sha256=hashlib.sha256(raw).hexdigest())


def review_command(command, work):
    """Keep provider/model options but restrict AC/V writes to their scratch cwd.

    The host captures the final answer outside the model sandbox. Evidence roots
    must never become --add-dir write grants. No approval can widen this scope.
    """
    paired = {'--add-dir', '--sandbox', '-s', '--ask-for-approval', '-a',
              '--cd', '-C', '--profile', '-p', '--permissions-profile', '-P'}
    flags = {'--full-auto', '--dangerously-bypass-approvals-and-sandbox', '--yolo'}
    protected = ('sandbox_', 'approval_policy', 'default_permissions', 'permissions',
                 'mcp_servers', 'features', 'plugins')
    result = command[:2]
    args = iter(command[2:-1])
    for arg in args:
        key = arg.split('=', 1)[0]
        if key in paired:
            if '=' not in arg:
                next(args)
        elif arg in flags:
            continue
        elif key in ('-c', '--config'):
            value = arg.split('=', 1)[1] if '=' in arg else next(args)
            if not value.split('=', 1)[0].strip().startswith(protected):
                result.extend(['-c', value])
        elif key in ('--enable', '--disable'):
            if '=' not in arg:
                next(args)
        else:
            result.append(arg)
    # An explicit absolute write root also avoids implicit /tmp or inherited
    # workspace grants. Requires a host CLI supporting named permissions.
    filesystem = '{":root"="read",' + json.dumps(str(work)) + '="write"}'
    # The hash-locked host creates a private CODEX_HOME with the actual model
    # provider. Keep that config; explicit profile overrides below restrict writes.
    result += ['-C', str(work)]
    for value in ('approval_policy="never"', 'default_permissions="robol2l_review"',
                  'permissions.robol2l_review.filesystem=' + filesystem,
                  'permissions.robol2l_review.network.enabled=false', 'mcp_servers={}'):
        result += ['-c', value]
    return result + command[-1:]


def player_command(command,work):
    result=review_command(command,work)
    for index,word in enumerate(result[:-1]):
        if word=='default_permissions="robol2l_review"':result[index]='default_permissions="robol2l_player"'
        elif word.startswith('permissions.robol2l_review.'):
            value=word.replace('permissions.robol2l_review.','permissions.robol2l_player.',1)
            if '.filesystem=' in value:
                # Official robosuite startup logs to /tmp/robosuite.log. This
                # engine supports directory grants; individual files panic.
                value='permissions.robol2l_player.filesystem={":root"="read",'+json.dumps(str(work))+'="write","/tmp"="write"}'
            elif value.endswith('network.enabled=false'):value=value.removesuffix('false')+'true'
            result[index]=value
    return result


def run(request):
    lock = json.loads(read_locked(request['host_lock']))
    if lock['schema_version'] != 'existing_codex_host_v1':
        raise ValueError('existing Codex host lock required')
    for key in ('launch', 'api_agent', 'client_env', 'codex'):
        read_locked(lock[key])
    read_locked(request['prompt']); read_locked(request['registry'])
    read_locked(request['child'])
    api = provider_module(lock['api_agent'])
    contract = request['model_contract']
    if contract != {'id': lock['model'], 'reasoning_effort': 'high'}:
        raise ValueError('existing host model/effort differs from frozen contract')
    # Original provider retains the existing credential source. Credentials never
    # enter the request/receipt, argv or the model prompt.
    original_provider = api.provider
    def checked_provider():
        config = original_provider()
        if config.get('RATS_ISAAC_MODEL') != lock['model']:
            raise ValueError('existing provider model changed')
        if not config.get('RATS_ISAAC_API_KEY') or not config.get('RATS_ISAAC_BASE_URL'):
            raise ValueError('existing provider is not configured')
        return config
    api.provider = checked_provider
    checked_provider()

    custom_builtins = dict(vars(builtins))
    original_import = builtins.__import__
    def own_import(name, *args, **kwargs):
        if name == 'api_agent':
            return api
        return original_import(name, *args, **kwargs)
    custom_builtins['__import__'] = own_import
    namespace = {'__name__': '_existing_training_host', '__file__': lock['launch']['path'],
                 '__builtins__': custom_builtins}
    exec(compile(read_locked(lock['launch']), lock['launch']['path'], 'exec'), namespace)
    # REPO still supplies the exact original perception endpoints/client_env;
    # only DATA is narrowed to this assigned run, rather than all prior runs.
    namespace['DATA'] = Path(request['data_root'])
    namespace['REPO'] = Path(lock['client_env']['path']).parent.parent
    original_run = subprocess.run
    def run_codex(command, **options):
        if command[:2] != ['codex', 'exec'] or 'resume' in command:
            raise ValueError('expected a fresh existing Codex exec session')
        if options.get('env') is None:
            raise ValueError('existing host did not supply its native environment')
        command = list(command); command[0] = lock['codex']['path']
        repo = str(namespace['REPO'])
        # The existing host already adds REPO/DATA. Use this task's immutable
        # runtime in place of the mutable original ASPIRE checkout.
        for index in range(len(command) - 1):
            if command[index] == '--add-dir' and command[index + 1] == repo:
                command[index + 1] = request['runtime_root']
        access = request.get('evidence_access')
        if access is not None:
            if access.get('mode') != 'read-only':
                raise ValueError('read-only evidence contract required')
            command = review_command(command, request['work'])
        elif 'compute_contract' in request:
            command=player_command(command,request['work'])
        else:
            for package in ('player', 'acv', 'tools'):
                command[-1:-1] = ['--add-dir', str(Path(request['main_root']) / package)]
        # Explicit CLI overrides preserve the host provider and match the
        # frozen contract for every Player, AC and V session.
        command[-1:-1] = ['-c', 'model_reasoning_effort="high"']
        environment = dict(options['env'])
        if os.environ.get('TG_TRAINING_PROCESS_OWNER'):
            environment['TG_TRAINING_PROCESS_OWNER'] = os.environ['TG_TRAINING_PROCESS_OWNER']
        runtime = Path(request['runtime_root'])
        # SDK source trees are read-only inside Player tools. Numba must compile
        # into the session workspace rather than shared source/user caches.
        cache = Path(request['work']).resolve() / '.cache' / 'numba'
        cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        environment['NUMBA_CACHE_DIR'] = str(cache)
        environment.update(LIBERO_CONFIG_PATH=str(runtime / '.libero'),
                           TG_BUNDLE_REGISTRY=request['registry']['path'],
                           CUDA_VISIBLE_DEVICES=request['gpu'],
                           MUJOCO_EGL_DEVICE_ID=request['gpu'],
                           PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
        environment['PATH'] = str(runtime / '.venv-libero/bin') + ':' + environment.get('PATH', '')
        # Discard inherited module search paths from the mutable host. Keep the
        # actual interpreter's verified .pth/bootstrap and this exact main root.
        environment.pop('PYTHONHOME', None)
        environment.pop('PYTHONSTARTUP', None)
        binding = request.get('import_binding')
        imports = None
        if binding is not None:
            if binding['main']['root'] != request['main_root']:
                raise ValueError('original main import binding changed')
            environment['PYTHONPATH'] = os.pathsep.join((binding['code_root'], request['main_root'], str(runtime / 'src')))
            imports = native_import_probe(binding, environment, Path(request['audit']))
        else:
            environment.pop('PYTHONPATH', None)
        admission = request.get('resource_admission')
        reservation = request.get('resource_reservation')
        descriptors = (request['owner_fd'],)
        if admission is not None:
            if reservation is None:
                raise ValueError('training admission has no inherited live reservation')
            path = Path(reservation['path']).resolve()
            if path.parent != Path(admission['budget']['directory']).resolve():
                raise ValueError('training reservation escaped shared budget')
            actual = os.fstat(reservation['fd']); expected = path.stat()
            if (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
                raise ValueError('training reservation descriptor changed')
            if json.loads(path.read_text())['resources'] != admission['resources']:
                raise ValueError('training reservation resources changed')
            environment['TG_NATIVE_SCENE_BUDGET'] = json.dumps(admission['budget'],sort_keys=True,separators=(',',':'))
            environment['TG_TRAINING_RESOURCE_ADMISSION'] = json.dumps(admission,sort_keys=True,separators=(',',':'))
            environment.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
            descriptors += (reservation['fd'],)
        elif reservation is not None:
            raise ValueError('training reservation requires an admission contract')
        options['env'] = environment
        options['pass_fds'] = descriptors
        # Original launch.json remains untouched. Record the actual adapter argv
        # and a strict non-secret environment projection before executing it.
        execution = dict(schema_version='existing_host_execution_v1', command=command,
            host_lock=request['host_lock'], child=request['child'],
            model_contract=contract, prompt=request['prompt'], python_imports=imports,
            work=request['work'], runtime_root=request['runtime_root'], registry=request['registry'],
            environment={key: environment[key] for key in
                ('LIBERO_CONFIG_PATH', 'TG_BUNDLE_REGISTRY', 'CUDA_VISIBLE_DEVICES',
                 'MUJOCO_EGL_DEVICE_ID', 'PATH', 'PYTHONDONTWRITEBYTECODE', 'PYTHONNOUSERSITE', 'NUMBA_CACHE_DIR')},
            controlled_pythonpath=environment.get('PYTHONPATH'))
        if admission is not None:
            execution['resource_admission'] = admission
            execution['resource_reservation'] = reservation
            for key in ('TG_NATIVE_SCENE_BUDGET', 'TG_TRAINING_RESOURCE_ADMISSION',
                        'OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
                execution['environment'][key] = environment[key]
        if access is not None:
            execution['evidence_access'] = access
        return execute_host(request,environment,execution,command,options,original_run)
    namespace['subprocess'] = types.SimpleNamespace(run=run_codex)
    sys.argv = [lock['launch']['path'], '--prompt', request['prompt']['path'],
                '--work', request['work'], '--audit', request['audit'],
                '--gpu', request['gpu']]
    namespace['main']()


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as source:
        run(json.load(source))
