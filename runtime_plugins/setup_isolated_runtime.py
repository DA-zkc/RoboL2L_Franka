"""Create an isolated mirror/venv without editing shared ASPIRE files.

This copies the fixed harness source verbatim, shares readonly third-party assets,
and installs the generated-suite bootstrap only in the new environment.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def copy_workflow_support(source,destination):
    source=Path(source).resolve(strict=True);destination=Path(destination).resolve(strict=True)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('workflow runtime must be outside shared source')
    hashes={}
    for relative in (Path('docs'),Path('.claude/skills/iterative-debugging')):
        origin=source/relative
        if not origin.exists():continue
        for path in sorted(origin.rglob('*')):
            local=path.relative_to(origin)
            # Default prior_skill_library remains empty; explicit runner-owned
            # prior paths continue to be handled by the unchanged Player.
            if relative.name=='iterative-debugging' and local.parts[0]=='skills':continue
            if not path.is_file():continue
            if not path.resolve().is_relative_to(source):raise ValueError('workflow dependency escapes source')
            target=destination/path.relative_to(source);raw=path.read_bytes()
            if target.exists():
                if target.is_symlink() or target.read_bytes()!=raw:raise ValueError('isolated workflow copy changed')
            else:
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
            hashes[str(path.relative_to(source))]=hashlib.sha256(raw).hexdigest()
    return hashes


def startup_line(source_sites, runtime_source, implementation):
    statements = ['import sys,site','sys.dont_write_bytecode=True']
    statements.extend(f'site.addsitedir({str(p)!r})' for p in source_sites)
    statements.extend([f'sys.path.insert(0, {str(runtime_source)!r})',
                       f'sys.path.insert(0, {str(implementation)!r})'])
    return '; '.join(statements) + '\n'


def harness_launcher_source(python):
    return (f'#!{python}\nfrom runtime_plugins.player_compute_client import main\n'
            '\nif __name__ == "__main__":\n    raise SystemExit(main())\n')


def setup(source, destination, implementation, compute_executor=None):
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    if destination.exists():
        raise ValueError('runtime destination exists; preserve it and select a new directory')
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('isolated runtime must be outside the shared ASPIRE root')
    implementation=Path(implementation).resolve(strict=True)
    frozen_code=None
    if (implementation/'runtime-code-manifest.json').is_file():
        from runtime_plugins.freeze_code import verify_code
        frozen_code=verify_code(implementation)
    destination.mkdir(parents=True)
    for name in ('src','configs','.libero'):
        shutil.copytree(source/name, destination/name, ignore=shutil.ignore_patterns('__pycache__'))
    for name in ('third_party','assets','skills','providers'):
        if (source/name).exists():
            (destination/name).symlink_to(source/name, target_is_directory=True)
    support_hashes=copy_workflow_support(source,destination)
    subprocess.run([sys.executable,'-m','venv','--without-pip','--system-site-packages',str(destination/'.venv-libero')], check=True)
    py = destination/'.venv-libero/bin/python'
    sites = json.loads(subprocess.check_output([str(py),'-c','import site,json; print(json.dumps(site.getsitepackages()))'],text=True))
    own_site = next(Path(p) for p in sites if Path(p).is_relative_to(destination))
    source_sites = json.loads(subprocess.check_output([str(source/'.venv-libero/bin/python'),'-c','import site,json; print(json.dumps(site.getsitepackages()))'],text=True))
    imports = startup_line(source_sites, destination/'src', implementation)
    (own_site/'00_tg_paths.pth').write_text(imports)
    bootstrap='import runtime_plugins.tg_generated_env; runtime_plugins.tg_generated_env.bootstrap()\n'
    if frozen_code:
        bootstrap=f'import runtime_plugins.freeze_code; runtime_plugins.freeze_code.verify_code({str(implementation)!r}); '+bootstrap
    (own_site/'01_tg_bootstrap.pth').write_text(bootstrap)
    cli = destination/'.venv-libero/bin/cap-harness'
    cli.write_text(harness_launcher_source(py))
    cli.chmod(0o755)
    hashes = {}
    for path in (source/'src').rglob('*.py'):
        rel = path.relative_to(source)
        actual = destination/rel
        if actual.read_bytes() != path.read_bytes():
            raise ValueError('harness copy changed during setup')
        hashes[str(rel)] = hashlib.sha256(path.read_bytes()).hexdigest()
    compute_reads=set(source_sites)
    for value in list(compute_reads):
        path=Path(value)
        if not path.exists():compute_reads.discard(value)
        else:compute_reads.add(str(path.resolve()))
    for name in ('third_party','assets'):
        if (source/name).exists():
            compute_reads.update((str(source/name),str((source/name).resolve())))
    executor_ref=None
    if compute_executor is not None:
        executor=Path(compute_executor).resolve(strict=True)
        executor_ref=dict(path=str(executor),sha256=hashlib.sha256(executor.read_bytes()).hexdigest())
    result = {'source_root':str(source),'isolated_root':str(destination),'source_hashes':hashes,
              'workflow_support_hashes':support_hashes,
              'harness_transport':'player-compute-v1',
              'compute_executor':executor_ref,'compute_read_paths':sorted(compute_reads),
              'harness_launcher':dict(path=str(cli),sha256=hashlib.sha256(cli.read_bytes()).hexdigest()),
              'outer_code_sha256':frozen_code['code_sha256'] if frozen_code else None,
              'execution_mode':'frozen_code' if frozen_code else 'bridge_fixture_mutable_code',
              'shared_files_modified':False,'python':str(py),'note':'Pinned native CLI with phase-scoped Player compute transport; no API changes.'}
    (destination/'isolation-manifest.json').write_text(json.dumps(result,indent=2))
    return result


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--source',required=True)
    p.add_argument('--destination',required=True)
    p.add_argument('--implementation',required=True)
    p.add_argument('--compute-executor')
    a=p.parse_args()
    print(json.dumps(setup(a.source,a.destination,a.implementation,a.compute_executor)))
