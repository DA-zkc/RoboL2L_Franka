"""Launch frozen outer orchestration by absolute script path after site startup.

Only this process's import path changes. Native subprocess environments and
locked interpreter/startup files remain untouched.
"""
import argparse
import json
from pathlib import Path
import runpy
import sys

PACKAGES=('task_generator','task_proposer','runtime_plugins')


def _check_loaded(code):
    for name,module in tuple(sys.modules.items()):
        if name.split('.')[0] not in PACKAGES:continue
        origin=getattr(module,'__file__',None)
        if origin is None or not Path(origin).resolve().is_relative_to(code):
            raise ValueError('preloaded outer module escaped selected frozen version: '+name)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--code',type=Path,required=True)
    parser.add_argument('--main-root',type=Path,required=True)
    parser.add_argument('--test-root',type=Path)
    parser.add_argument('--module',default='task_generator.business_runtime')
    parser.add_argument('--site-packages',type=Path,action='append',default=[],help='Additional dependency directory under -S; .pth files are never executed')
    args,rest=parser.parse_known_args(argv)
    if args.site_packages and not sys.flags.no_site:
        raise ValueError('explicit dependency directories require Python -S')
    if sys.flags.no_site:
        # Keep the venv path before resolving the executable symlink: -S on
        # older Python versions resets sys.prefix to the base interpreter.
        venv=Path(sys.executable).absolute().parent.parent
        dependencies=[venv/'lib'/('python'+str(sys.version_info.major)+'.'+str(sys.version_info.minor))/'site-packages']+args.site_packages
        for directory in dependencies:
            directory=directory.resolve(strict=True)
            if not directory.is_dir():raise ValueError('dependency directory missing')
            sys.path.append(str(directory))
    code=args.code.resolve(strict=True);main_root=args.main_root.resolve(strict=True)
    if Path(__file__).resolve()!=code/'runtime_plugins/run_outer.py':
        raise ValueError('launcher must be executed from selected frozen outer code')
    _check_loaded(code)
    sys.path[:0]=[str(code)]+([str(args.test_root.resolve(strict=True))] if args.test_root else [])+[str(main_root)]
    from runtime_plugins.freeze_code import verify_code
    manifest=verify_code(code)
    from task_generator.training_runner import original_main_binding
    import task_generator,task_proposer,runtime_plugins
    _check_loaded(code)
    for package in (task_generator,task_proposer,runtime_plugins):
        if Path(package.__file__).resolve().parents[1]!=code:raise ValueError('outer package origin changed')
    binding=original_main_binding()
    if Path(binding['root']).resolve()!=main_root:raise ValueError('original main import root changed')
    print(json.dumps(dict(outer_code_sha256=manifest['code_sha256'],original_files_verified=len(binding['files']),native_runtime_unchanged=True)),file=sys.stderr,flush=True)
    sys.argv=[args.module]+(rest[1:] if rest[:1]==['--'] else rest)
    runpy.run_module(args.module,run_name='__main__')


if __name__=='__main__':main()
