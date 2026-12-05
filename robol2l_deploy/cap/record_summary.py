"""Evidence-based archive summaries; legacy missing fields remain unknown."""
import json


def summarize_record(value, folder):
    references = value.get('reference_material')
    if references is None:
        # A surviving input can prove presence. Incomplete historical input
        # coverage cannot prove that no reference was ever supplied.
        names = set()
        for path in (folder / 'model-requests').glob('*.json'):
            try:
                request = json.loads(path.read_text())
                for message in request.get('messages', []):
                    for block in message.get('content', []) if isinstance(message.get('content'), list) else []:
                        if block.get('type') != 'text':
                            continue
                        text = block['text']
                        if 'Library / 资料名称: ' in text:
                            names.add(text.split('Library / 资料名称: ', 1)[1].splitlines()[0])
                        try:
                            context = json.loads(text)
                            if isinstance(context, dict) and context.get('skills', {}).get('name'):
                                names.add(context['skills']['name'])
                        except (ValueError, TypeError, AttributeError):
                            pass
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        references = dict(status='present' if names else 'unknown', names=sorted(names), source='archived_model_inputs')
    versions = value.get('versions', [])
    return dict(schema=1, references=references,
                success_versions=[v['version'] for v in versions if v.get('outcome') == 'task_complete'
                                  and v.get('completion_report', {}).get('outcome') == 'success'],
                attempts=value.get('attempts', 0), maximum_attempts=8,
                attempt_policy=value.get('attempt_policy', 'legacy_executed_program'),
                programs=sum(len(v.get('programs', [v])) for v in versions),
                uncounted_programs=sum(p.get('counted') is False for v in versions for p in v.get('programs', [])),
                reason_code=value.get('status'), reason=value.get('reason', ''),
                error_category=value.get('error_category'))
