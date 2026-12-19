"""Convert a checked workbench session to a separate Runtime calibration file."""

import argparse
import hashlib
import json
import math
from pathlib import Path


CHECK_LIMITS = {
    'prediction_rms_px': 2,
    'board_origin_difference_mm': 3,
    'board_rotation_difference_deg': 1,
}


def export(session_dir, role):
    session = json.loads((session_dir / 'session.json').read_text(encoding='utf-8'))
    candidate_name = session.get('candidate')
    if not candidate_name or Path(candidate_name).name != candidate_name:
        raise ValueError('Save a candidate in the workbench before exporting.')
    raw = (session_dir / candidate_name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != session.get('candidate_sha256'):
        raise ValueError('The saved candidate does not match the session digest.')

    heldout = set(session['heldout_samples'])
    rows = {row['index']: row for row in session['rows'] if row['role'] == 'heldout' and row['index'] in heldout}
    if session['status'] != 'consistency_passed' or len(heldout) < 3 or heldout != rows.keys():
        raise ValueError('Collect at least three independent checks for the saved candidate.')
    for row in rows.values():
        check = row['validation']
        if check.get('candidate_sha256') != digest or check.get('passed') is not True:
            raise ValueError('An independent check failed or belongs to a different candidate.')
        for field, limit in CHECK_LIMITS.items():
            value = check[field]
            if isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= limit:
                raise ValueError(f'Independent check outside tolerance: {field}.')

    candidate = json.loads(raw)
    serial = session['camera_serial']
    if candidate.get('camera_serial') != serial or candidate.get('units') != 'meters':
        raise ValueError('The camera identity or length unit differs from the recorded session.')
    data = {
        'session_id': session['id'],
        'camera_serial': serial,
        'camera_frame': 'color_optical',
        'units': 'meters',
        'intrinsics': session['intrinsics'],
        'source_candidate_sha256': digest,
    }
    if role == 'global':
        if candidate.get('parent_frame') != 'base':
            raise ValueError('A global calibration must be relative to the robot base.')
        data.update(
            camera_model='Orbbec Gemini 435Le',
            parent_frame='base',
            status='active_runtime_configuration',
            T_base_camera=candidate['T_base_Gemini_color'],
        )
    else:
        if candidate.get('parent_frame') != 'EE' or candidate['F_T_EE'] != session['F_T_EE']:
            raise ValueError('The wrist calibration must use the recorded end-effector frame.')
        data.update(
            camera_model='Orbbec Gemini 305',
            parent_frame='EE',
            status='validated',
            T_EE_camera=candidate['T_EE_camera'],
            F_T_EE=session['F_T_EE'],
        )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('role', choices=('global', 'wrist'))
    parser.add_argument('session_dir', type=Path, help='Workbench run folder containing session.json')
    parser.add_argument('output', type=Path, help='New JSON file for a local station configuration')
    args = parser.parse_args()
    try:
        data = export(args.session_dir, args.role)
        body = (json.dumps(data, indent=2, allow_nan=False) + '\n').encode('utf-8')
        with args.output.open('xb') as stream:
            stream.write(body)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f'Calibration export failed: {exc}\n')
    print(f'{hashlib.sha256(body).hexdigest()}  {args.output}')


if __name__ == '__main__':
    main()
