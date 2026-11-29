"""Conservative evidence for skipping a reset after a non-actuating attempt.

No endpoint comparison can prove a dispatched motion never moved. Any dispatch,
invalid sample or measured change therefore keeps the human reset boundary.
"""
import numpy as np


class MotionEvidence:
    # Twelve physical zero-dispatch rounds showed joint deltas up to
    # 1.002e-5 rad and velocity estimates up to 2.474e-3 rad/s. These
    # measurement tolerances never override dispatch, fault or missing-data gates.
    JOINT_TOLERANCE_RAD = 1e-4
    VELOCITY_TOLERANCE_RAD_S = 3e-3
    GRIPPER_TOLERANCE_NORMALIZED = 1e-4

    def __init__(self, dispatch_count):
        self.dispatch_count = dispatch_count
        self.reference = None
        self.samples = 0
        self.invalid = False
        self.changed = False
        self.max_joint_delta = self.max_speed = self.max_gripper_delta = 0.

    def observe(self, state):
        try:
            def field(name):
                return state[name] if isinstance(state, dict) else getattr(state, name)
            q, dq, grip = (field(n) for n in ('joint_positions', 'joint_velocities', 'gripper_positions'))
            arms = sorted(q)
            if not arms or set(arms) != set(dq) or set(arms) != set(grip):
                raise ValueError('incomplete_state')
            joints = {a: np.asarray(q[a], dtype=float).copy() for a in arms}
            speeds = {a: np.asarray(dq[a], dtype=float) for a in arms}
            widths = {a: float(grip[a]) for a in arms}
            for a in arms:
                if (joints[a].ndim != 1 or not joints[a].size or speeds[a].shape != joints[a].shape
                        or not np.isfinite(joints[a]).all() or not np.isfinite(speeds[a]).all()
                        or not np.isfinite(widths[a])):
                    raise ValueError('invalid_state')
            if self.reference is None:
                self.reference = (joints, widths)
            baseline, opening = self.reference
            if set(baseline) != set(arms) or any(baseline[a].shape != joints[a].shape for a in arms):
                raise ValueError('robot_identity_changed')
            self.max_joint_delta = max(self.max_joint_delta, *(float(np.max(np.abs(joints[a]-baseline[a]))) for a in arms))
            self.max_speed = max(self.max_speed, *(float(np.max(np.abs(speeds[a]))) for a in arms))
            self.max_gripper_delta = max(self.max_gripper_delta, *(abs(widths[a]-opening[a]) for a in arms))
            self.changed |= (self.max_joint_delta > self.JOINT_TOLERANCE_RAD
                             or self.max_speed > self.VELOCITY_TOLERANCE_RAD_S
                             or self.max_gripper_delta > self.GRIPPER_TOLERANCE_NORMALIZED)
            self.samples += 1
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            self.invalid = True

    def report(self, dispatch_count):
        sent = dispatch_count-self.dispatch_count
        verified = sent == 0 and self.samples >= 2 and not self.invalid and not self.changed
        return dict(verified_no_motion=verified, dispatches=sent, samples=self.samples,
                    reason='no_dispatch_and_stationary_samples' if verified else
                    'motion_dispatched' if sent else 'measurement_unavailable' if self.invalid or self.samples < 2 else 'measured_state_changed',
                    max_joint_delta_rad=self.max_joint_delta, max_joint_speed_rad_s=self.max_speed,
                    max_gripper_delta_normalized=self.max_gripper_delta,
                    joint_tolerance_rad=self.JOINT_TOLERANCE_RAD,
                    velocity_tolerance_rad_s=self.VELOCITY_TOLERANCE_RAD_S,
                    gripper_tolerance_normalized=self.GRIPPER_TOLERANCE_NORMALIZED)
