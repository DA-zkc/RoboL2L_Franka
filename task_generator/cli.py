"""Shared calibration and acceptance commands; never start the inner loop."""
import argparse
import json
from pathlib import Path
from task_proposer.artifacts import file_ref, read_ref


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m task_generator')
    commands = parser.add_subparsers(dest='command', required=True)
    catalog = commands.add_parser('prepare-catalog', help='publish explicitly selected source versions and public source geometry')
    catalog.add_argument('--spec', required=True, type=Path)
    catalog.add_argument('--out', required=True, type=Path)
    for name, description in (
        ('calibrate', 'calibrate common checks using the all-family matrix'),
        ('acceptance', 'qualify all families using one calibrated runtime'),
    ):
        command = commands.add_parser(name, help=description)
        command.add_argument('--matrix', required=True, type=Path)
        command.add_argument('--families', choices=['all'], default='all')
        command.add_argument('--runtime-config', required=True, type=Path)
        command.add_argument('--parallel-slots', type=int)
        command.add_argument('--out', required=True, type=Path)
        command.add_argument('--resume', action='store_true')
    handoff = commands.add_parser('prepare-acceptance', help='revalidate calibration and publish the common production runtime')
    handoff.add_argument('--calibration-report', required=True, type=Path)
    handoff.add_argument('--runtime-config', required=True, type=Path)
    handoff.add_argument('--out', required=True, type=Path)
    preparation = commands.add_parser('prepare-runtime', help='derive the full source matrix and bind one shared frozen runtime')
    preparation.add_argument('--source-spec', required=True, type=Path)
    preparation.add_argument('--runtime-spec', required=True, type=Path)
    preparation.add_argument('--out', required=True, type=Path)
    finalization = commands.add_parser('finalize-generated', help='Resume verified generated configurations through common registration and freeze')
    finalization.add_argument('--spec', required=True, type=Path)
    finalization.add_argument('--checkpoint', required=True, type=Path)
    finalization.add_argument('--out', required=True, type=Path)
    finalization.add_argument('--resume', action='store_true')
    qualification = commands.add_parser('qualify-generated', help='Run generated configurations through the common compile, verifier and freeze graph')
    qualification.add_argument('--spec', required=True, type=Path)
    qualification.add_argument('--out', required=True, type=Path)
    qualification.add_argument('--resume', action='store_true')
    delivery = commands.add_parser('handoff-generated', help='Deliver frozen tasks to the unchanged original loop without model execution')
    delivery.add_argument('--report', required=True, type=Path)
    delivery.add_argument('--runner-config', required=True, type=Path)
    delivery.add_argument('--original-store', required=True, type=Path)
    delivery.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == 'prepare-catalog':
        from .catalog_publication import prepare_catalog_release
        result = prepare_catalog_release(read_ref(file_ref(args.spec)), output=args.out)
        print(json.dumps(result, sort_keys=True))
        return 0
    if args.command == 'handoff-generated':
        from .generated_finalization import handoff_generated
        ref=handoff_generated(file_ref(args.report),file_ref(args.runner_config),original_store=args.original_store,output=args.out)
        print(json.dumps(dict(report=ref,training_started=False),sort_keys=True))
        return 0

    if args.command in ('finalize-generated','qualify-generated'):
        from .generated_finalization import finalize_generated
        checkpoint=file_ref(args.checkpoint) if args.command=='finalize-generated' else None
        ref=finalize_generated(file_ref(args.spec),checkpoint,output=args.out,resume=args.resume)
        report=read_ref(ref)
        print(json.dumps(dict(report=ref,qualified_cases=sum(c['qualified'] for c in report['cases']),training_started=False),sort_keys=True))
        return 0

    if args.command == 'prepare-runtime':
        from .runtime_preparation import prepare_runtime_inputs
        result = prepare_runtime_inputs(read_ref(file_ref(args.source_spec)),
            read_ref(file_ref(args.runtime_spec)), output=args.out)
        print(json.dumps(dict(status='prepared', **result, qualified=False), sort_keys=True))
        return 0
    if args.command == 'prepare-acceptance':
        from .calibration_handoff import prepare_production_runtime
        ref = prepare_production_runtime(file_ref(args.calibration_report),
            read_ref(file_ref(args.runtime_config)), args.out)
        print(json.dumps(dict(status='prepared', runtime_config=ref, training_started=False), sort_keys=True))
        return 0
    if args.command == 'calibrate':
        from .calibration_driver import run_calibration_runtime as run
    else:
        from .acceptance_runtime import run_qualification_matrix as run
    ref = run(file_ref(args.matrix), read_ref(file_ref(args.runtime_config)),
              output=args.out, parallel_slots=args.parallel_slots, resume=args.resume)
    report = read_ref(ref)
    summary = dict(status=report['status'], phase=report['phase'], report=ref)
    if args.command == 'calibrate':
        summary.update(calibrated_scopes=len(report['promotions']),
                       total_scopes=report['calibration_scope_count'])
    else:
        summary.update(qualified_cases=sum(row['qualified'] for row in report['cases']),
                       total_cases=len(report['cases']))
    print(json.dumps(summary, sort_keys=True))
    return 0 if report['status'] == 'pass' else 2
