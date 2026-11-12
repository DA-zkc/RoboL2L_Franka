import argparse
import json
from pathlib import Path
from .contracts import parse_json, validate_document
from .pipeline import ProposalPipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description='Outer task proposals and contract validation')
    subs = parser.add_subparsers(dest='command', required=True)
    check = subs.add_parser('check-contracts')
    check.add_argument('--examples', type=Path, required=True)
    check.add_argument('--allow-examples', action='store_true')
    propose=subs.add_parser('propose')
    propose.add_argument('--snapshot',type=Path,required=True)
    propose.add_argument('--out',type=Path,required=True)
    propose.add_argument('--model-config',type=Path,required=True)
    propose.add_argument('--batch-id',required=True)
    propose.add_argument('--allow-examples',action='store_true')
    for command in ('consume-response','prepare-generator'):
        step=subs.add_parser(command)
        step.add_argument('--request',type=Path,required=True)
        step.add_argument('--response' if command=='consume-response' else '--inputs',type=Path,required=True)
        step.add_argument('--allow-examples',action='store_true')
    run=subs.add_parser('run-request')
    run.add_argument('--request',type=Path,required=True)
    run.add_argument('--allow-examples',action='store_true')
    for command in ('snapshot', 'tick', 'status'):
        subs.add_parser(command)
    args = parser.parse_args(argv)
    if args.command in ('snapshot','tick','status'):
        parser.error(f'{args.command} has not been implemented; no task was started')
    try:
        if args.command=='run-request':
            from .api_driver import execute_request
            result=execute_request(args.request,allow_examples=args.allow_examples)
        elif args.command=='propose':
            p=ProposalPipeline(args.out,args.model_config,allow_examples=args.allow_examples)
            result={'status':'awaiting_model','requests':[p.start(parse_json(args.snapshot.read_bytes()),args.batch_id)]}
        elif args.command in ('consume-response','prepare-generator'):
            request=parse_json(args.request.read_bytes())
            p=ProposalPipeline.from_request(args.request,allow_examples=args.allow_examples)
            if args.command=='consume-response':result=p.accept(request['request_id'],args.response.read_text())
            else:result={'status':'awaiting_model','requests':[p.resolve(request['request_id'],parse_json(args.inputs.read_bytes()))]}
        else:result=None
        if result is not None:
            print(json.dumps(result,ensure_ascii=False,allow_nan=False));return 0
        paths = sorted(args.examples.glob('*.json'))
        if not paths:
            raise ValueError('no JSON documents found')
        for path in paths:
            value = parse_json(path.read_text())
            validate_document(value['schema_version'], value, allow_examples=args.allow_examples)
        print(json.dumps({'validated': len(paths), 'example_only_allowed': args.allow_examples}))
        return 0
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        parser.error(str(exc))
