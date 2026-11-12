"""Versioned contracts and single-pass prompt rendering; no simulator imports."""
from functools import lru_cache
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
FAMILIES = frozenset([f'F{i:02}' for i in range(1, 11)] + ['F11a', 'F11b', 'Mix'])
TEMPLATES = {s: ROOT / 'prompts' / f'{s}.md' for s in ('coverage', 'propose', 'review')}
TEMPLATES['resolve'] = ROOT.parent / 'task_generator' / 'prompts' / 'resolve.md'
TOKEN = re.compile(r'<<([A-Z_]+)>>')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_json(text):
    def pairs(items):
        result = {}
        for k, v in items:
            require(k not in result, f'duplicate JSON key: {k}')
            result[k] = v
        return result
    def nonfinite(value):
        raise ValueError(f'nonfinite JSON number: {value}')
    return json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite)


@lru_cache(maxsize=1)
def schema():
    from jsonschema import Draft202012Validator
    value = parse_json((ROOT / 'schemas' / 'contracts.schema.json').read_text())
    Draft202012Validator.check_schema(value)
    return value


def output_schema(kind):
    value = schema()
    names = [name for name, spec in value['$defs'].items()
             if spec.get('properties', {}).get('schema_version', {}).get('const') == kind]
    require(len(names) == 1, f'unknown document kind: {kind}')
    needed=set()
    def visit(spec):
        if isinstance(spec,dict):
            if '$ref' in spec:
                ref=spec['$ref'];require(ref.startswith('#/$defs/'),'external schema reference is not allowed')
                name=ref.removeprefix('#/$defs/')
                if name not in needed:
                    needed.add(name);visit(value['$defs'][name])
            for k,v in spec.items():
                if k!='$ref':visit(v)
        elif isinstance(spec,list):
            for item in spec:visit(item)
    root={'$ref':'#/$defs/'+names[0]};visit(root)
    return {'$schema': value['$schema'], '$defs': {k:value['$defs'][k] for k in sorted(needed)}, **root}


def unique(items, label):
    require(len(items) == len(set(items)), f'duplicate {label}')


def _finite(value):
    if type(value) is float:
        require(math.isfinite(value), 'nonfinite number')
    elif isinstance(value, dict):
        for item in value.values():
            _finite(item)
    elif isinstance(value, list):
        for item in value:
            _finite(item)


def _production(value):
    if isinstance(value,dict):
        require(value.get('example_only') is not True, 'nested example artifact is not production evidence')
        for item in value.values():
            _production(item)
    elif isinstance(value,list):
        for item in value:
            _production(item)


def _dag(ids,edges):
    unique(ids,'graph node')
    remaining = set(ids)
    require(all(a in remaining and b in remaining and a != b for a, b in edges), 'invalid order edge')
    while remaining:
        roots = {v for v in remaining if not any(b == v and a in remaining for a, b in edges)}
        require(bool(roots), 'goal order cycle')
        remaining -= roots


def _goal(goal):
    ids = [c['id'] for c in goal['conditions']]
    edges = goal['order_edges']
    require(goal['mode'] == 'ordered_events' or not edges, 'unexpected goal order')
    _dag(ids,edges)


def _task(task):
    ids = [e['id'] for e in task['entities']]
    unique(ids, 'entity')
    _goal(task['goal'])
    for ref in task['references']:
        unique([r['role'] for r in ref['role_bindings']], 'structure role binding')
        require(all(set(r['entities']) <= set(ids) for r in ref['role_bindings']), 'unbound role entity')
    for condition in task['goal']['conditions']:
        require(condition['subject'] in ids, 'unknown goal subject')
        target = condition['target']
        require(target is None or target.split('.')[0] in set(ids) | {'workspace'}, 'unknown goal target')
    if task['family'] == 'F05':
        require(bool(task['goal']['process_constraints']), 'pushing requires a process checker')


def _inputs(data):
    space = data['task_space']
    require(set(data['research_contract']['family_ids']) == FAMILIES, 'incomplete family IDs')
    require({f['family'] for f in space['families']} == FAMILIES, 'incomplete family catalog')
    unique([f['family'] for f in space['families']], 'family')
    slots = space['slots']
    require(len(slots) in (0, 3), 'allocation requires three slots')
    unique([s['family'] for s in slots], 'slot family')
    unique([s['slot_id'] for s in slots], 'slot ID')
    profiles = {p['id'] for p in space['profiles']}
    unique([p['id'] for p in space['profiles']], 'profile ID')
    unique([a['asset_ref'] for a in space['assets']], 'asset ID')
    for asset in space['assets']:
        require(asset['physical_definition_ref'] in profiles, 'unknown physical profile')
        unique([p['name'] for p in asset['parts']], 'asset part')
        require(all(p['profile_ref'] in profiles for p in asset['parts']), 'unknown part profile')
    for structure in space['structures']:
        _goal(structure['goal_template'])
        roles = {r['role'] for r in structure['roles']}
        require(all(set(n['roles']) <= roles for n in structure['operation_graph']['nodes']), 'unknown operation role')
        require(all(r['max_count'] is None or r['max_count'] >= r['min_count'] for r in structure['roles']), 'invalid role count')
        graph=structure['operation_graph']
        _dag([n['id'] for n in graph['nodes']],graph['edges'])
    evidence = {r['id'] for r in data['feedback_summaries']['evidence_registry']}
    gaps = data['feedback_summaries']['gap_candidates']
    unique([g['gap_id'] for g in gaps], 'gap ID')
    for gap in gaps:
        require((gap['purpose'] == 'coverage') == (gap['perspective'] == 'none'), 'gap perspective mismatch')
        require(set(gap['evidence_refs']) <= evidence, 'unknown gap evidence')
    for slot in slots:
        require(any(all(g[k] == slot[k] for k in ('family','purpose','gap_id')) for g in gaps), 'slot is not a supplied gap')
    for result in data['feedback_summaries']['task_results']:
        for side in ('baseline_final', 'guided_final'):
            m = result[side]
            if m:
                require((m['status'] == 'solved') == (m['solve_iterations'] is not None), 'invalid solve iterations')
                require(m['status'] != 'solved' or m['final_successes'] == 15, 'solved requires all seeds')


def validate_document(kind, value, *, allow_examples=False):
    from jsonschema import Draft202012Validator
    _finite(value)
    errors = sorted(Draft202012Validator(output_schema(kind)).iter_errors(value), key=lambda e: str(e.path))
    require(not errors, str(errors[0]) if errors else '')
    require(allow_examples or value.get('example_only') is False, 'example artifacts are not production evidence')
    if not allow_examples:
        _production(value)
    if kind == 'proposer_inputs_v1':
        _inputs(value)
    elif kind == 'task_definition_v1':
        _task(value)
    elif kind == 'batch_v1':
        unique([p['slot_id'] for p in value['proposals']], 'proposal slot')
        tasks = []
        for p in value['proposals']:
            require((p['status'] == 'proposed') == (p['task'] is not None), 'proposal status/task mismatch')
            require((p['status'] == 'unsupported') == bool(p['reason_codes']), 'proposal diagnostic mismatch')
            if p['task']:
                _task(p['task'])
                tasks.append(p['task'])
        unique([t['family'] for t in tasks], 'proposal family')
        unique([t['task_id'] for t in tasks], 'task ID')
    elif kind == 'generator_result_v1':
        require((value['status'] == 'resolved') == (value['config'] is not None), 'generator config mismatch')
        require(value['status'] != 'skip' or bool(value['diagnostics']), 'skip requires diagnostic')
        if value['config']:
            validate_document('resolved_config_v1', value['config'], allow_examples=allow_examples)
            require(value['task_id'] == value['config']['definition']['task_id'], 'generator task mismatch')
    elif kind == 'resolved_config_v1':
        task = value['definition']
        _task(task)
        expected = {e['id']:e['asset_ref'] for e in task['entities']}
        require({b['entity']:b['asset_ref'] for b in value['asset_bindings']} == expected, 'asset bindings mismatch')
        unique([b['entity'] for b in value['asset_bindings']], 'asset binding')
        unique([p['entity'] for p in value['initialization_parameters']], 'initialization entity')
        require({p['entity'] for p in value['initialization_parameters']} == set(expected), 'incomplete initialization')
        for p in value['initialization_parameters']:
            unique([j['joint_ref'] for j in p['joints']], 'initialization joint')
            for joint in p['joints']:
                lo,hi=joint['range_rad_or_m']
                require(lo<=hi and (joint['distribution']!='constant' or lo==hi), 'invalid joint distribution range')
        require(value['runtime_profile'] == task['runtime_profile'] and value['verification_profile'] == task['verification_profile'] and value['checker_profile'] == task['goal']['checker_profile'], 'changed approved profile')
    elif kind == 'verifier_report_v1':
        require((value['scope'] == 'global') == (value['seed'] is None), 'verification scope mismatch')
        checks = value['checks']
        required = [c['status'] for c in checks if c['required']]
        require(bool(required) and 'not_applicable' not in required, 'required checks absent')
        result = 'fail' if any(c['status'] == 'fail' for c in checks) else 'unknown' if 'unknown' in required else 'pass'
        require(value['status'] == result, 'verification result contradicts evidence')
    elif kind == 'seed_manifest_v1':
        candidate, passed = value['candidate_seed_ids'], value['passed_seed_ids']
        selected = [s['seed'] for s in value['selected']]
        for rows in (candidate, passed, selected):
            unique(rows, 'seed')
        require(set(selected) <= set(passed) <= set(candidate), 'selected seed has not passed')
        require(selected == sorted(selected), 'selected seeds must be ordered')
    elif kind == 'delivery_v1':
        require(value['status'] != 'delivered' or value['receipt'] is not None, 'delivery missing receipt')
    return value


def template_fields(stage):
    require(stage in TEMPLATES, 'unknown prompt stage')
    return set(TOKEN.findall(TEMPLATES[stage].read_text()))


def render_prompt(stage, inputs):
    fields = template_fields(stage)
    require(fields <= inputs.keys(), 'missing prompt inputs: ' + ', '.join(sorted(fields - inputs.keys())))
    return TOKEN.sub(lambda m: json.dumps(inputs[m[1]], ensure_ascii=False, allow_nan=False), TEMPLATES[stage].read_text())
