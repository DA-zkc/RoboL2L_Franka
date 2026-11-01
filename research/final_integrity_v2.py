"""Read-only cross-run audit; writes one new immutable researcher report."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(root, expected):
    return [name for name, digest in expected.items()
            if not (root / name).is_file() or sha(root / name) != digest]


def main():
    original = read(ROOT / 'versions/v0.1-smoke-preservation.json')
    old = ROOT / 'runs/smoke-20261101-actor-v1'
    frozen = read(ROOT / 'versions/v0.2.0/manifest.json')
    runs = [ROOT / f'runs/libero{task}-v0.2.0-r1' for task in (5, 0, 7)]
    manifests = [read(p / 'manifest.json') for p in runs]
    dispatches = [read(p / 'native-dispatch-prompt.json') for p in runs]
    common_inputs = ['input/system.md', 'input/runner.md', 'input/dispatch.md', 'input/api.md']
    data = {
        'old_run_files': len(original),
        'old_run_modified_or_missing': compare(old, original),
        'old_run_added_files': sorted(str(p.relative_to(old)) for p in old.rglob('*')
                                      if p.is_file() and str(p.relative_to(old)) not in original),
        'frozen_source_modified_or_missing': compare(ROOT, frozen['files']),
        'archive_modified_or_missing': compare(ROOT / 'versions/v0.2.0', frozen['files']),
        'same_runtime_source_hashes': all(m['source_hashes'] == manifests[0]['source_hashes'] for m in manifests),
        'common_input_hashes': {name: [sha(p / 'workspace' / name) for p in runs] for name in common_inputs},
        'same_dispatch_template': len({d['template_sha256'] for d in dispatches}) == 1,
        'native_dispatch_text_hashes_valid': all(hashlib.sha256(d['text'].encode()).hexdigest() == d['sha256'] for d in dispatches),
        'runs': [],
    }
    for p, m in zip(runs, manifests):
        assignment = read(p / 'workspace/input/assignment.json')
        audit = read(p / 'audit-v2.json')
        native = read(p / 'native-audit-v1.json')
        host = read(p / 'host.json')
        other_run_mentions = []
        for line in Path(host['session_file']).read_text().splitlines():
            row = json.loads(line)
            payload = row.get('payload', {})
            if row.get('type') != 'response_item' or payload.get('type') != 'custom_tool_call':
                continue
            # Tool input only; never inspect or reproduce private reasoning.
            paths = re.findall(r'/home/solution/RoboL2L/runs/([A-Za-z0-9_.-]+)', payload.get('input', ''))
            for name in paths:
                if name != p.name:
                    other_run_mentions.append({'call_id': payload.get('call_id'), 'run': name})
        data['runs'].append({
            'run': str(p.relative_to(ROOT)), 'actor_version': m['actor_version'],
            'record_protocol': m['schema_version'], 'task': assignment['task'],
            'empty_prior_experience': assignment['prior_task_experience'] == [],
            'meta_guidance_null': assignment['meta_guidance'] is None,
            'source_and_evidence_integrity': audit['integrity_ok'],
            'native_model_contexts': native['actual_model_contexts'],
            'excluded_path_mentions': native['excluded_path_mentions'],
            'other_run_path_mentions_in_tool_inputs': other_run_mentions,
            'pending_reviews': audit['pending_reviews'],
            'pending_feedback': audit['pending_feedback'],
        })
    data['same_common_inputs'] = all(len(set(hashes)) == 1 for hashes in data['common_input_hashes'].values())
    data['passed'] = (not any(data[k] for k in ['old_run_modified_or_missing', 'old_run_added_files',
                     'frozen_source_modified_or_missing', 'archive_modified_or_missing'])
                     and data['same_runtime_source_hashes'] and data['same_common_inputs']
                     and data['same_dispatch_template'] and data['native_dispatch_text_hashes_valid']
                     and all(r['source_and_evidence_integrity'] and r['empty_prior_experience']
                             and r['meta_guidance_null'] and not r['excluded_path_mentions']
                             and not r['other_run_path_mentions_in_tool_inputs']
                             and not r['pending_reviews'] and r['pending_feedback'] is None
                             and r['native_model_contexts'] == [{'effort': 'high', 'model': 'gpt-6-astra'}]
                             for r in data['runs']))
    with (ROOT / 'reports/v0.2-final-integrity.json').open('x') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    print(json.dumps(data, indent=2))


if __name__ == '__main__':
    main()
