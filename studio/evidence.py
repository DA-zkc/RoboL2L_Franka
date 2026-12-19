"""Read immutable experiment evidence within its recorded session."""
from pathlib import Path
import json
import re


def evidence(root, session, kind, name=None):
    if not re.fullmatch(r'[\w-]{1,96}', session, re.ASCII):
        raise ValueError('invalid_session')
    folder = Path(root).resolve() / session

    def regular(path):
        if not path.resolve().is_relative_to(folder) or not path.is_file():
            raise ValueError('missing_evidence')
        return path

    if folder.is_symlink():
        raise ValueError('invalid_session')
    record_file = regular(folder / 'experiment.json')
    if kind == 'initial-image':
        if not name or not re.fullmatch(r'[A-Za-z0-9_-]+\.jpg', name):
            raise ValueError('invalid_frame')
        record = json.loads(record_file.read_text())
        if name not in [x.get('file') for x in (record.get('initial') or {}).get('images', [])]:
            raise ValueError('unrecorded_frame')
        return regular(folder / name).read_bytes(), 'image/jpeg'
    requests = folder / 'model-requests'
    if requests.is_symlink():
        raise ValueError('invalid_requests')
    fields = ('request_id', 'phase', 'version', 'program_id', 'status', 'started_s', 'messages_sha256')
    def read(path):
        item = json.loads(regular(path).read_text())
        if item.get('request_id') != path.stem:
            raise ValueError('invalid_request_binding')
        return item
    if kind == 'requests':
        result = [{k: v.get(k) for k in fields} for p in requests.glob('*.json')
                  if re.fullmatch('[0-9a-f]{32}', p.stem) for v in [read(p)]]
        return sorted(result, key=lambda v: v['started_s'] or 0, reverse=True), 'application/json'
    if kind == 'request' and name and re.fullmatch('[0-9a-f]{32}', name):
        item = read(requests / (name + '.json'))
        return {k: item.get(k) for k in (*fields, 'model','messages','boundary')}, 'application/json'
    raise ValueError('unknown_evidence')
