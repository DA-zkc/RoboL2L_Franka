"""Measured version accounting. Never uses planned motion as physical evidence."""
import hashlib
from pathlib import Path

import numpy as np

POLICY_NAME = 'measured_motion_v1'
JOINT_BOUNDARY = .02
TCP_BOUNDARY = .005


class AttemptMotion:
    def __init__(self, initial, before, *, synthetic=False, prior=None):
        self.initial = initial
        self.synthetic = synthetic
        self.last = None
        self.travel = np.zeros(7)
        self.max_joint = self.max_tcp = 0.
        self.gripper = False
        self.blockers = set()
        self.dispatches = self.receipts = self.samples = 0
        self.traces = []
        if prior:
            # A recovery never erases travel already spent in this version.
            self.travel = np.asarray(prior['joint_travel_rad'], dtype=float)
            self.max_joint = prior['max_initial_joint_delta_rad']
            self.max_tcp = prior['max_initial_tcp_delta_m']
        self.observe(before)

    def observe(self, state):
        try:
            def get(value, key):
                return value[key] if isinstance(value, dict) else getattr(value, key)
            q = np.asarray(get(state, 'joint_positions')['primary'], dtype=float)
            p = np.asarray(get(get(state, 'end_effector_poses')['primary'], 'position'), dtype=float)
            self.positions(q[None, :], p[None, :])
        except (KeyError, AttributeError, TypeError, ValueError):
            self.blockers.add('state_unavailable')

    def positions(self, joints, positions=None):
        q = np.asarray(joints, dtype=float)
        if q.ndim != 2 or q.shape[1] != 7 or not len(q) or not np.isfinite(q).all():
            raise ValueError('invalid_measured_joints')
        initial = np.asarray(self.initial['joint_positions']['primary'])
        self.max_joint = max(self.max_joint, float(np.abs(q - initial).max()))
        path = q if self.last is None else np.vstack([self.last, q])
        self.travel += np.abs(np.diff(path, axis=0)).sum(axis=0)
        self.last = q[-1].copy()
        self.samples += len(q)
        if positions is not None:
            p = np.asarray(positions, dtype=float)
            if p.shape != (len(q), 3) or not np.isfinite(p).all():
                raise ValueError('invalid_measured_tcp')
            origin = np.asarray(self.initial['end_effector_poses']['primary']['position'])
            self.max_tcp = max(self.max_tcp, float(np.linalg.norm(p - origin, axis=1).max()))

    def event(self, kind, data):
        if kind == 'dispatch':
            self.dispatches += 1
            if data['operation'] in ('set_gripper', 'set_grippers', 'open_gripper', 'close_gripper'):
                self.gripper = True
            elif data['operation'] != 'execute_trajectory':
                self.blockers.add('unclassified_dispatch')
        elif kind == 'outcome_unknown':
            self.blockers.add('outcome_unknown')
            diagnostics = data.get('diagnostics') or {}
            if not self.synthetic and diagnostics.get('control_trace'):
                self.native_trace(diagnostics)
        elif kind == 'execution':
            self.receipts += 1
            result = data['result']
            diagnostics = result.diagnostics or {}
            if diagnostics.get('outcome') == 'not_started':
                return
            if not result.ok:
                self.blockers.add('unsuccessful_motion_receipt')
            if data['operation'] == 'execute_trajectory' and not self.synthetic:
                self.native_trace(diagnostics.get('native_receipt', diagnostics))

    def native_trace(self, receipt):
        # Only the installed adapter supplies this path; generated code cannot
        # supply a receipt. Read actual q, never reference_q or a target path.
        try:
            trace = receipt['control_trace']
            path = Path(trace['path'])
            with np.load(path, allow_pickle=False) as data:
                q = data['q']
                stamps = data['reference_time_s'].reshape(-1)
                if len(stamps) != len(q) or len(q) < 2 or not np.isfinite(stamps).all():
                    raise ValueError('incomplete_trace')
                duration = (receipt.get('controller_report') or {}).get('control_duration_s', float('nan'))
                # Native traces are sampled at 1 kHz. Detect clipped/ring-buffer
                # traces; a missing interval cannot authorize same-scene repair.
                # Partial fault traces can still prove that a boundary was reached.
                if (not np.isfinite(duration) or duration < 0 or stamps[0] > .002
                        or stamps[-1] < duration - .002 or np.any(np.diff(stamps) < 0)
                        or np.any(np.diff(stamps) > .002)):
                    self.blockers.add('incomplete_native_trace')
                from robol2l_deploy.platforms.franka.cap.planning import Kinematics
                kin = Kinematics()
                positions = np.array([kin.forward(row)[:3, 3] for row in q])
                self.positions(q, positions)
                self.traces.append(dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                                        samples=len(q), source='native_measured_q'))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.blockers.add('native_trace_unavailable')

    def report(self):
        blockers = set(self.blockers)
        if self.dispatches != self.receipts:
            blockers.add('missing_terminal_receipt')
        if self.samples < 2:
            blockers.add('insufficient_samples')
        moved = bool(self.travel.max() >= JOINT_BOUNDARY or self.max_joint >= JOINT_BOUNDARY
                     or self.max_tcp >= TCP_BOUNDARY)
        counted = moved or self.gripper
        return dict(counted=counted, eligible=not counted and not blockers,
                    classification='unknown' if blockers else 'motion' if moved else
                    'gripper_command' if self.gripper else 'below_motion_threshold',
                    blockers=sorted(blockers), joint_travel_rad=self.travel.tolist(),
                    max_joint_travel_rad=float(self.travel.max()),
                    max_initial_joint_delta_rad=self.max_joint, max_initial_tcp_delta_m=self.max_tcp,
                    joint_threshold_rad=JOINT_BOUNDARY, tcp_threshold_m=TCP_BOUNDARY,
                    gripper_dispatched=self.gripper, dispatches=self.dispatches, receipts=self.receipts,
                    samples=self.samples, traces=self.traces, synthetic=self.synthetic,
                    evidence_source='mock_states' if self.synthetic else 'runtime_states_and_native_measured_q')
