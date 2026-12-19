"""Install the locked reference perception stack or validate local staging. No devices."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SERVICES = ('sam3', 'contact_graspnet')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def check_sources(lock, install):
    for name in SERVICES:
        spec = lock[name]
        path = ROOT/'vendor'/spec['vendor']
        if install and not path.exists():
            path.parent.mkdir(exist_ok=True)
            run('git', 'clone', '--no-checkout', '--', spec['repository'], path)
            run('git', '-C', path, 'checkout', '--detach', spec['commit'])
        if not (path/'.git').exists():
            raise ValueError(f'Missing source checkout: {path}')
        head = subprocess.check_output(['git','-C',path,'rev-parse','HEAD'], text=True).strip()
        if head != spec['commit']:
            raise ValueError(f'Preserving existing {path}. Expected {spec["commit"]}')
        run('git', '-C', path, 'diff', '--quiet', 'HEAD', '--')
        if install and (path/'.gitmodules').exists():
            run('git', '-C', path, 'submodule', 'update', '--init', '--recursive')


def copy_checked(src, dst, expected):
    if dst.exists():
        if sha(dst) != expected:
            raise ValueError(f'Refusing to overwrite different file: {dst}')
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        staged = Path(tmp)/dst.name
        shutil.copyfile(src, staged)
        if sha(staged) != expected:
            raise ValueError('Source changed during staging')
        if os.name == 'nt':
            os.rename(staged, dst)  # Windows rename refuses to replace an existing file.
        else:
            os.link(staged, dst)


def stage(lock, sources, config=None):
    for name in SERVICES:
        if sha(sources[name]) != lock[name]['weights_sha256']:
            raise ValueError('Checkpoint digest mismatch: ' + name)
    checkpoint = ROOT/'vendor'/lock['contact_graspnet']['vendor']/'checkpoints/contact_graspnet'
    if config is not None:
        copy_checked(config, checkpoint/'config.yaml', sha(config))
    if not (checkpoint/'config.yaml').is_file():
        raise ValueError('Supply --grasp-config with the matching upstream checkpoint config.yaml')
    folder = ROOT/'.robol2l/perception'
    files = {'sam3':folder/'sam3.pt', 'contact_graspnet':checkpoint/'checkpoints/model.pt'}
    manifest = {}
    for name, dst in files.items():
        expected = lock[name]['weights_sha256']
        copy_checked(sources[name], dst, expected)
        manifest[name] = dict(path=str(dst.resolve()), sha256=expected)
    manifest['contact_graspnet']['config_sha256'] = sha(checkpoint/'config.yaml')
    with tempfile.NamedTemporaryFile('w', dir=folder, delete=False, encoding='utf-8') as tmp:
        json.dump(manifest, tmp, indent=2)
    os.replace(tmp.name, folder/'weights.json')
    return manifest


def install_environment(lock, wheel):
    env = ROOT/'.robol2l/venv-perception'
    python = env/'bin/python'
    if not python.exists():
        run(sys.executable, '-m', 'venv', env)
    run(python, '-c', 'import sys; sys.exit(sys.version_info[:2] != (3,12))')
    pip = [python, '-m','pip','install']
    cuda = lock['torch'].split('+')[1]
    run(*pip, '--index-url', 'https://download.pytorch.org/whl/'+cuda,
        'torch=='+lock['torch'], 'torchvision=='+lock['torchvision'])
    run(python, '-c', 'import torch; assert torch.cuda.is_available(), "CUDA unavailable"')
    if wheel:
        run(*pip, 'wheel')
        with tempfile.TemporaryDirectory() as directory:
            run(python, 'scripts/prepare_decord_wheel.py', wheel, directory)
            run(*pip, Path(directory)/'decord-0.6.0-cp312-none-manylinux2010_x86_64.whl')
    run(*pip, '-r', 'config/dependencies/perception-requirements.txt', '-e', ROOT/'vendor'/lock['sam3']['vendor'])
    run(python, '-m', 'pip', 'check')
    run(python, '-c', 'from cap_harness.providers.sam3 import service; from cap_harness.providers.graspnet import service')
    with (ROOT/'.robol2l/perception/environment.txt').open('w') as out:
        subprocess.run([python, '-m', 'pip', 'freeze'], stdout=out, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sam3', type=Path, required=True)
    parser.add_argument('--grasp', type=Path, required=True)
    parser.add_argument('--grasp-config', type=Path)
    parser.add_argument('--decord-wheel', type=Path)
    parser.add_argument('--verify-only', action='store_true', help='Check both external weights without downloads or writes')
    args = parser.parse_args()
    lock = json.loads((ROOT/'config/dependencies/perception-lock.json').read_text())
    sources = {'sam3':args.sam3.resolve(), 'contact_graspnet':args.grasp.resolve()}
    try:
        if not args.verify_only and (sys.version_info[:2] != (3,12) or sys.platform != 'linux'):
            raise ValueError('Install on the target Linux CPython 3.12 host')
        for name in SERVICES:
            if sha(sources[name]) != lock[name]['weights_sha256']:
                raise ValueError('Checkpoint digest mismatch: '+name)
        if args.verify_only:
            print('Both external checkpoint digests match. No services tested.')
            return
        check_sources(lock, True)
        stage(lock, sources, args.grasp_config)
        install_environment(lock, args.decord_wheel.resolve() if args.decord_wheel else None)
        print('Installed. Run the offline RGB-D smoke test before enabling hardware.')
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f'Perception setup failed: {exc}\n')


if __name__ == '__main__':
    main()
