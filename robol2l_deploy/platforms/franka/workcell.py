"""Bind checked FR3 calibration sessions to a new local station, without opening hardware."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[3]
ROLES = ('global', 'wrist')


def identity(cfg):
    return {key: cfg[key] for key in (
        'station', 'robot_ip', 'robot_model', 'workcell_id', 'robot_asset_id',
        'gripper_model', 'tool_asset_id', 'global_serial', 'wrist_serial',
        'global_calibration_sha256', 'wrist_calibration_sha256')}


def validate(cfg):
    from robol2l_deploy.common.geometry import matrix
    if (cfg.get('reference_only') or cfg.get('station') != 'fr3-single' or cfg.get('motion_enabled') is not False
            or cfg.get('robot_model') != 'FR3' or cfg.get('wrist_backend') != 'orbbec_gemini305'
            or cfg.get('initial_position_file') != 'initial-position.json'
            or not re.fullmatch('[0-9a-f]{32}', str(cfg.get('workcell_id')))):
        raise ValueError('Local workcell required. See docs/calibration.md before connecting.')
    ipaddress.IPv4Address(cfg['robot_ip'])
    for field in ('robot_asset_id', 'tool_asset_id', 'gripper_model'):
        if not isinstance(cfg.get(field), str) or not cfg[field].strip():
            raise ValueError('Missing ' + field)
    if cfg['global_serial'] == cfg['wrist_serial']:
        raise ValueError('Camera serials must be distinct')
    for role in ROLES:
        raw = Path(cfg[role+'_calibration']).read_bytes()
        if hashlib.sha256(raw).hexdigest() != cfg[role+'_calibration_sha256']:
            raise ValueError(role + ' calibration changed; create a new station')
        data = json.loads(raw)
        expected = ('base', 'active_runtime_configuration') if role == 'global' else ('EE', 'validated')
        if (data['camera_serial'] != cfg[role+'_serial'] or data['units'] != 'meters'
                or (data['parent_frame'], data['status']) != expected
                or not re.fullmatch('[a-f0-9]{64}', data['source_candidate_sha256'])):
            raise ValueError(role + ' camera identity, frame or validation mismatch')
        matrix(data['T_base_camera' if role == 'global' else 'T_EE_camera'])
        if role == 'wrist':
            matrix(data['F_T_EE'])
    return identity(cfg)


def create(output, ip, robot, tool, sessions):
    from robol2l_deploy.platforms.franka.calibration.tools.export_runtime_calibration import export
    from robol2l_deploy.platforms.franka.cap.common import config
    output = output.resolve()
    if output.exists():
        raise FileExistsError('Choose a fresh station directory')
    cfg = json.loads((ROOT/'config/reference/station.json').read_text(encoding='utf-8'))
    cfg.pop('reference_only', None)
    cfg.update(workcell_id=uuid.uuid4().hex, robot_ip=ip, robot_asset_id=robot,
               tool_asset_id=tool, initial_position_file='initial-position.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary:
        stage = Path(temporary)
        for role in ROLES:
            data = export(sessions[role], role)
            raw = (json.dumps(data, indent=2, allow_nan=False) + '\n').encode()
            path = stage / (role+'-calibration.json')
            path.write_bytes(raw)
            cfg[role+'_serial'] = data['camera_serial']
            cfg[role+'_calibration'] = path.name
            cfg[role+'_calibration_sha256'] = hashlib.sha256(raw).hexdigest()
        (stage/'station.json').write_text(json.dumps(cfg, indent=2)+'\n', encoding='utf-8')
        validate(config(stage/'station.json'))
        os.rename(stage, output)
    return output/'station.json'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--robot-ip', required=True)
    parser.add_argument('--robot-id', required=True, help='Locally verified serial or unique asset label')
    parser.add_argument('--tool-id', required=True, help='Installed hand, fingers and mounting revision')
    parser.add_argument('--global-session', type=Path, required=True)
    parser.add_argument('--wrist-session', type=Path, required=True)
    args = parser.parse_args()
    try:
        path = create(args.output, args.robot_ip, args.robot_id, args.tool_id,
                      dict(zip(ROLES, (args.global_session, args.wrist_session))))
        print('Created local station without an initial target:', path)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f'Station creation failed: {exc}\n')


if __name__ == '__main__':
    main()
