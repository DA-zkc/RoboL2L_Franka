"""A human-recorded arm and gripper reference shared by tasks at one station."""
import hashlib
import json
import math
import os
import time
from pathlib import Path
from uuid import uuid4


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def valid_gripper(positions):
    opening = positions.get('primary') if isinstance(positions, dict) else None
    return type(opening) in (int, float) and math.isfinite(opening) and 0 <= opening <= 1


class InitialPositionStore:
    def __init__(self, path, identity, synthetic):
        self.path = Path(path)
        self.identity = identity
        self.synthetic = bool(synthetic)

    def load(self, required=False):
        if not self.path.exists():
            if required:
                raise ValueError('initial_position_not_configured')
            return None
        try:
            value = json.loads(self.path.read_text())
            if not isinstance(value, dict):
                raise ValueError('invalid')
            data = {k:v for k,v in value.items() if k != 'sha256'}
            positions = data['joint_positions']
            names = data['joint_names']
            if (data['schema'] != 1 or data['source'] != 'human_confirmed_measurement'
                    or data['identity'] != self.identity or data['synthetic'] is not self.synthetic
                    or type(data['timestamp_s']) not in (int, float) or not math.isfinite(data['timestamp_s'])
                    or data['embodiment'] != 'franka_fr3'
                    or set(positions) != {'primary'} or set(names) != {'primary'}
                    or len(positions['primary']) != 7 or len(names['primary']) != 7
                    or len(set(names['primary'])) != 7
                    or any(not isinstance(n, str) or not n for n in names['primary'])
                    or any(type(q) not in (int, float) or not math.isfinite(q) for q in positions['primary'])
                    or value['sha256'] != digest(data)):
                raise ValueError('invalid')
            if 'gripper_positions' in data and not valid_gripper(data['gripper_positions']):
                raise ValueError('invalid')
            return value
        except (ValueError, KeyError, TypeError, OverflowError):
            raise ValueError('initial_position_invalid_or_station_changed') from None

    def snapshot(self):
        try:
            value = self.load()
            return dict(required=True, configured=value is not None, reference=value)
        except (OSError, ValueError):
            return dict(required=True, configured=False, reference=None,
                        error='initial_position_invalid_or_station_changed')

    def measurement(self, state):
        from robol2l_deploy.runtime import public
        data = dict(schema=1, source='human_confirmed_measurement', timestamp_s=time.time(),
                    identity=self.identity, synthetic=self.synthetic, embodiment=state.embodiment,
                    joint_names=public(state.joint_names), joint_positions=public(state.joint_positions),
                    gripper_positions=public(state.gripper_positions),
                    end_effector_poses=public(state.end_effector_poses))
        # Validate before touching the destination or its history.
        if (not valid_gripper(data['gripper_positions']) or state.embodiment != 'franka_fr3' or set(data['joint_positions']) != {'primary'}
                or len(data['joint_positions']['primary']) != 7
                or len(data['joint_names'].get('primary', [])) != 7
                or len(set(data['joint_names']['primary'])) != 7
                or any(type(q) not in (int, float) or not math.isfinite(q)
                       for q in data['joint_positions']['primary'])):
            raise ValueError('initial_position_invalid_measurement')
        return dict(data, sha256=digest(data))

    def save(self, state):
        value = self.measurement(state)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            old = self.path.read_bytes()
            history = self.path.parent/'initial-position-history'
            history.mkdir(exist_ok=True)
            backup = history/(hashlib.sha256(old).hexdigest()+'.json')
            if not backup.exists():
                backup.write_bytes(old)
        temporary = self.path.with_name('.'+self.path.name+'.'+uuid4().hex+'.tmp')
        try:
            with temporary.open('x') as stream:
                json.dump(value, stream, indent=2, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
        return value
