"""Desk brake and stopped-fault mode operations under the Runtime lease.

Credentials and control tokens are never persisted or returned. Operator actions
are separate, verified requests; no forced takeover or automatic recovery chain.
"""
import os
import json
import time
from uuid import uuid4


def rejection_details(error):
    allowed = {'TaskRunning', 'BrakesInOperation', 'SafeInputInvalid', 'EmergencyStopPressed',
        'ExternalEnablingDevicePressed', 'GuidingEnabled', 'RecoverableSafetyErrorActive',
        'MonitoredStandstill', 'FeatureNotInstalled', 'WrongOperatingMode', 'BrakesClosed',
        'LifetimeConfirmationNeeded', 'RecoverableErrorActive', 'SafetySettingsUnvalidated',
        'AckPending', 'JointErrorRemaining', 'NoAckRequired', 'NoViolationActive',
        'RecoveryActive', 'SafetyRecoveryActive', 'WrongViolationRecoveryType', 'NoJointRecoveryRequired'}
    try:
        raw = getattr(error, 'message', '')
        value = json.loads(raw) if isinstance(raw, str) and len(raw) <= 8192 else {}
        items = value.get('details', [])
        return [x for x in items if isinstance(x, str) and x in allowed] if isinstance(items, list) else []
    except (ValueError, TypeError, AttributeError):
        return []


def start_blocker(state):
    if state['recovery']: return 'desk_recovery_pending'
    if state['operating_mode'] != 'Execution': return 'desk_execution_required'
    if state['fci'] != 'Active': return 'desk_fci_inactive'
    if state['brake_state'] != 'Unlocked': return 'desk_brakes_locked'
    return None


def validate_credentials(value):
    if not isinstance(value, dict) or set(value) != {'username', 'password'}:
        raise ValueError('desk_credentials_required')
    if any(not isinstance(value[k], str) or not value[k] or '\x00' in value[k]
           or len(value[k]) > 4096 for k in ('username', 'password')):
        raise ValueError('desk_credentials_required')
    if not value['username'].strip(): raise ValueError('desk_credentials_required')
    return dict(value)


class DeskControl:
    """One process-local Desk session owned by the installed Runtime adapter."""
    def __init__(self, address):
        self.address = address
        self.desk = None
        self.credentials = None
        self.recovery_view = None
        self._pending_release = None
        self._grant_uncertain = False

    panel_present = None

    def require_page(self):
        if self.panel_present is not None and not self.panel_present():
            raise ValueError('live_control_page_required')

    def request_control(self, desk):
        self.require_page()
        # A lost response to :take can register a holder before franky learns
        # its token. Keep that uncertainty until a device read resolves it.
        try:
            desk.take_control(wait_timeout=30, force=False)
        except Exception as error:
            if (type(error).__name__ != 'TakeControlTimeoutError'
                    and getattr(error, 'http_code', None) not in (400, 401, 403, 409, 424)):
                self._grant_uncertain = True
            raise
        self._grant_uncertain = False
        self.require_page()

    def connection(self, username, password):
        import franky
        if self._pending_release is not None and not self.close()['ok']:
            raise RuntimeError('desk_control_release_failed')
        credentials = (username, password)
        if self.desk is not None and self.credentials != credentials:
            if not self.close()['ok']:
                raise RuntimeError('desk_control_release_failed')
        if self.desk is None:
            self.desk = franky.Desk(self.address, username, password, token_storage=False)
            self.credentials = credentials
        if not self.desk.is_open:
            self.desk.open(timeout=35)  # Must outlast the 30-second control request.
        return self.desk

    def close(self):
        """Release only our token, verify remotely, and retain failed cleanup for retry."""
        desk = self.desk
        if desk is None:
            return {'ok': True, 'control_release_confirmed': True, 'ownership_after': 'no_local_session'}
        after = 'no_local_token'
        try:
            if not desk.is_open and not self._grant_uncertain and self._pending_release is None and desk.control_token_id is None:
                # A failed login never acquired control and needs no network cleanup.
                self.desk = self.credentials = self.recovery_view = None
                return {'ok': True, 'control_release_confirmed': True, 'ownership_after': after}
            if not desk.is_open:
                desk.open(timeout=5)
            if self._pending_release is None and desk.control_token_id is not None:
                self._pending_release = (desk.control_token_id, desk.username)
            if self._pending_release is not None:
                token_id, username = self._pending_release
                def ownership():
                    from franky.desk import NO_TOKEN_ID
                    state = desk.send_api_request('/api/system/control-token', method='GET')
                    # FR3 returns {} when no session holds control.
                    if not isinstance(state, dict) or (state and not {'owner', 'tokenId'}.intersection(state)):
                        raise ValueError('desk_invalid_status')
                    if token_id is NO_TOKEN_ID:
                        # Old firmware cannot distinguish same-name sessions.
                        if state.get('owner') == username or state.get('tokenId') is not None:
                            raise ValueError('desk_owner_identity_unverified')
                        return 'other_session' if state.get('owner') else 'unowned'
                    current = state.get('tokenId')
                    if current is None and state.get('owner'):
                        raise ValueError('desk_owner_identity_unverified')
                    return ('unowned' if current is None else 'this_session'
                            if str(current) == str(token_id) else 'other_session')
                if ownership() == 'this_session':
                    try:
                        desk.release_control()
                    except Exception:
                        # A lost reply may follow a successful release. Read before retrying.
                        if ownership() == 'this_session':
                            raise
                after = ownership()
                if after == 'this_session':
                    raise RuntimeError('desk_control_release_not_confirmed')
            if self._grant_uncertain:
                state = self.control_status(desk)
                after = state['control_status']
                if after != 'unowned' and not (after == 'other_session' and
                        state['control_owner'] and state['control_owner'] != desk.username):
                    raise RuntimeError('desk_owner_identity_unverified')
            desk.close()
        except Exception:
            # Keep credentials/token in memory. Never replace this owner after a failed release.
            return {'ok': False, 'error': 'desk_control_release_failed',
                    'control_release_confirmed': False}
        self.desk = None
        self.credentials = None
        self.recovery_view = None
        self._pending_release = None
        self._grant_uncertain = False
        return {'ok': True, 'control_release_confirmed': True, 'ownership_after': after}

    @staticmethod
    def control_status(desk):
        """Expose ownership, never the authentication token or control-token identifier."""
        try:
            state = desk.send_api_request('/api/system/control-token', method='GET')
            if not isinstance(state, dict) or (state and not {'owner', 'tokenId'}.intersection(state)):
                raise ValueError('desk_invalid_status')
            owner = state.get('owner')
            if owner is not None and (not isinstance(owner, str) or len(owner) > 128):
                raise ValueError('desk_invalid_status')
            from franky.desk import NO_TOKEN_ID
            current, local = state.get('tokenId'), desk.control_token_id
            if current is None and owner or local is NO_TOKEN_ID and (current is not None or owner):
                return dict(has_control=None, control_owner=owner, control_status='unknown')
            owned = local is not None and current is not None and str(local) == str(current)
            return dict(has_control=owned, control_owner=owner, control_status='this_session' if owned
                        else 'other_session' if current is not None else 'unowned')
        except Exception:
            return dict(has_control=None, control_owner=None, control_status='unknown')

    def unlock(self):
        return unlock_joints(self.address, control=self)

    @staticmethod
    def recovery_descriptor(raw):
        """Keep only schema-defined fields, never arbitrary server data."""
        if raw is None: return None
        kinds = {'SafetyError', 'SafeInputUnacknowledged', 'LifetimeStatusExceeded',
                 'SelfTestsElapsed', 'GenericJointError', 'JointPositionError',
                 'JointLimitViolation', 'SafetyRuleViolation'}
        if (not isinstance(raw, dict) or raw.get('type') not in kinds
                or set(raw) - {'type', 'safeInputs', 'safetyErrors', 'joints'}):
            raise ValueError('desk_invalid_status')
        value = {'type': raw['type']}
        allowed = {'safeInputs': {'SafeInputX32', 'SafeInputX33'},
                   'safetyErrors': {'EmergencyStopError', 'SafeInputX32Error', 'SafeInputX33Error',
                       'ExternalEnablingDeviceError', 'GuidingEnablingDeviceError',
                       'SafeArmConnectionError', 'EnvironmentDataTimeout'},
                   'joints': set(range(1, 8))}
        for key, options in allowed.items():
            if key in raw:
                items = raw[key]
                if not isinstance(items, list) or not items or any(type(i) not in (str, int) or i not in options for i in items):
                    raise ValueError('desk_invalid_status')
                value[key] = sorted(set(items))
        return value

    @staticmethod
    def confirmable(recovery):
        return bool(recovery and (
            recovery['type'] == 'SafetyError' and recovery.get('safetyErrors') or
            recovery['type'] == 'SafeInputUnacknowledged' and recovery.get('safeInputs')))

    def status(self, desk):
        previous, self.recovery_view = self.recovery_view, None
        mode = desk.send_api_request('/api/system/operating-mode', method='GET')['status']
        fci = desk.send_api_request('/api/fci', method='GET')['status']
        joints = desk.send_api_request('/api/arm/joints', method='GET')
        if (mode not in ('Programming', 'Execution', 'SafetyRecovery', 'SelfTest', 'Undefined')
                or fci not in ('Active', 'Inactive') or not isinstance(joints, list) or len(joints) != 7
                or {j.get('joint') for j in joints} != set(range(1, 8))
                or any(j.get('brakeStatus') not in ('Locked', 'Unlocked') for j in joints)):
            raise ValueError('desk_invalid_status')
        raw = desk.send_api_request('/api/safety/recovery', method='GET')
        recovery = self.recovery_descriptor(raw.get('recovery'))
        now = time.monotonic()
        self.recovery_view = previous if previous and previous[2] == recovery and now-previous[1] < 55 else (uuid4().hex, now, recovery)
        view_id = self.recovery_view[0]
        brakes = {j['brakeStatus'] for j in joints}
        return dict(operating_mode=mode, fci=fci, brake_state=next(iter(brakes)) if len(brakes)==1 else 'Mixed',
                    **self.control_status(desk), recovery=recovery, recovery_view_id=view_id,
                    confirmable=self.confirmable(recovery))

    def operate(self, action, recovery_view_id=None):
        """Host-only actions; Execution explicitly includes verified FCI activation."""
        if action not in ('status', 'acquire', 'programming', 'execution', 'enable_fci', 'confirm_recovery'):
            raise ValueError('invalid_desk_action')
        if action != 'status': self.require_page()
        if action == 'execution':
            self.recovery_view = None
            mode = self.mode('Execution')
            receipt = dict(ok=False, operation='execution', mode_result=mode,
                           operating_mode=mode.get('operating_mode', 'unknown'),
                           command_sent=mode['command_sent'], synthetic=False, physical_evidence=False)
            if not mode['ok']:
                return dict(receipt, error=mode.get('error'), failed_stage='execution',
                            rejection_details=mode.get('rejection_details', []))
            fci = self.operate('enable_fci')
            return dict(receipt, ok=fci['ok'], fci_result=fci, fci=fci.get('fci', 'unknown'),
                        command_sent=mode['command_sent'] or fci['command_sent'],
                        physical_evidence=bool(fci['ok'] and fci.get('physical_evidence')),
                        rejection_details=fci.get('rejection_details', []),
                        **({} if fci['ok'] else dict(error=fci.get('error'), failed_stage='fci')))
        if action == 'programming':
            self.recovery_view = None
            return self.mode('Programming')
        receipt = dict(ok=False, operation=action, command_sent=False, synthetic=False, physical_evidence=False)
        username, password = os.environ.get('FRANKA_DESK_USERNAME', ''), os.environ.get('FRANKA_DESK_PASSWORD', '')
        if not username or not password: return dict(receipt, error='desk_credentials_missing')
        try:
            if action == 'status' and (self._pending_release is not None or
                    self.desk is not None and self.credentials != (username, password)):
                return dict(receipt,error='desk_control_release_pending')
            desk = self.connection(username, password)
            if action == 'confirm_recovery':
                view, self.recovery_view = self.recovery_view, None  # Single-use, including failed requests.
                if not view or view[0] != recovery_view_id or time.monotonic()-view[1] > 60:
                    return dict(receipt, error='desk_recovery_view_expired')
                if not self.confirmable(view[2]):
                    return dict(receipt, error='desk_recovery_requires_special_procedure')
                if not desk.has_control: self.request_control(desk)
                current = self.recovery_descriptor(desk.send_api_request('/api/safety/recovery', method='GET').get('recovery'))
                if current != view[2] or time.monotonic()-view[1] > 60:
                    return dict(receipt, error='desk_recovery_changed_refresh')
                self.require_page()
                receipt['command_sent'] = True
                desk.send_control_api_request('/api/safety/recovery:confirm', content=current)
                after = self.recovery_descriptor(desk.send_api_request('/api/safety/recovery', method='GET').get('recovery'))
                receipt.update(ok=after is None, recovery=after, physical_evidence=True)
                if after is not None: receipt['error'] = 'desk_recovery_still_required'
            elif action == 'enable_fci':
                before = self.status(desk)
                def ready(state):
                    return state['recovery'] is None and state['operating_mode']=='Execution' and state['brake_state']=='Unlocked'
                if not ready(before):
                    return dict(receipt, error='desk_execution_not_ready', state=before)
                if before['fci'] != 'Active' and not desk.has_control:
                    self.request_control(desk)
                    # The operator may have changed mode, brakes, or FCI while
                    # the grant dialog was open. Discard the pre-grant sample.
                    before = self.status(desk)
                    if not ready(before):
                        return dict(receipt, error='desk_execution_not_ready', state=before)
                if before['fci'] != 'Active':
                    self.require_page()
                    receipt['command_sent'] = True
                    desk.enable_fci()
                # Activation may be acknowledged before the read endpoint changes.
                # Poll status only. A missing response must never repeat activation.
                started = time.monotonic()
                reads = 0
                while True:
                    fci = desk.send_api_request('/api/fci', method='GET')['status']
                    reads += 1
                    elapsed = time.monotonic() - started
                    receipt.update(verification_reads=reads, verification_elapsed_s=round(elapsed, 3))
                    if fci not in ('Active', 'Inactive'):
                        raise ValueError('desk_invalid_status')
                    if fci == 'Active' or not receipt['command_sent'] or elapsed >= 5:
                        break
                    time.sleep(min(.2, 5 - elapsed))
                receipt.update(ok=fci == 'Active', fci=fci, physical_evidence=True)
                if not receipt['ok']: receipt['error'] = 'desk_fci_not_confirmed'
            elif action == 'acquire':
                if not desk.has_control:
                    receipt['command_sent'] = True
                    self.request_control(desk)
                receipt.update(ok=bool(desk.has_control), physical_evidence=True)
                if not receipt['ok']: receipt['error'] = 'desk_control_unavailable'
            else:
                state = self.status(desk)
                state['start_blocker'] = start_blocker(state)
                receipt.update(ok=True, state=state, physical_evidence=True)
        except Exception as error:
            code = getattr(error, 'http_code', None)
            receipt['rejection_details'] = rejection_details(error)
            receipt.update(ok=False, error='live_control_page_required' if str(error)=='live_control_page_required' else
                'desk_authentication_failed' if code in (401, 403) else
                'desk_control_unavailable' if type(error).__name__ == 'TakeControlTimeoutError' else
                'desk_action_rejected' if code in (400, 409, 424) else
                'desk_action_outcome_unknown' if receipt['command_sent'] else 'desk_connection_or_status_failed')
        return receipt

    def programming(self):
        return self.mode('Programming')

    def mode(self, target):
        """Switch mode, verify it, and retain this service's control session.

        This never acknowledges safety errors, recovers, unlocks or enables FCI.
        A rejected request leaves the operator to switch in Desk.
        """
        self.require_page()
        if target not in ('Programming', 'Execution'): raise ValueError('invalid_desk_mode')
        prefix = 'desk_programming' if target == 'Programming' else 'desk_execution'
        receipt = dict(ok=False, operation='set_mode_' + target.lower(), operating_mode='unknown',
                       command_sent=False, synthetic=False, physical_evidence=False)
        username = os.environ.get('FRANKA_DESK_USERNAME', '')
        password = os.environ.get('FRANKA_DESK_PASSWORD', '')
        if not username or not password:
            return dict(receipt, error='desk_credentials_missing')
        try:
            desk = self.connection(username, password)
            legacy = callable(getattr(desk, 'set_mode_programming', None))
            change = getattr(desk, 'set_mode_' + target.lower(), None)
            if legacy and callable(change):
                read_mode = lambda: desk.operating_mode.value
            else:
                # Current Desk API v1, verified against the device's read-only
                # /api/deskapi.json. franky exposes Execution but lacks this
                # Programming convenience method; use its authenticated client.
                read_mode = lambda: desk.send_api_request('/api/system/operating-mode', method='GET')['status']
                change = lambda: desk.send_control_api_request('/api/system/operating-mode:change',
                    content={'desiredOperatingMode': target})
            before = read_mode()
            receipt['operating_mode'] = before
            if before != target:
                if not desk.has_control:
                    self.request_control(desk)
                self.require_page()
                receipt['command_sent'] = True
                change()
                deadline = time.monotonic() + 5
                while True:
                    state = read_mode()
                    receipt['operating_mode'] = state
                    if state == target:
                        break
                    if time.monotonic() >= deadline:
                        receipt['error'] = prefix + '_not_confirmed'
                        return receipt
                    time.sleep(.2)
            receipt.update(ok=True, physical_evidence=True,
                           already_programming=target == 'Programming' and before == target,
                           control_retained=bool(desk.has_control))
        except Exception as error:
            code = getattr(error, 'http_code', None)
            receipt['rejection_details'] = rejection_details(error)
            receipt['error'] = ('live_control_page_required' if str(error)=='live_control_page_required' else
                'desk_authentication_failed' if code in (401, 403) else
                'desk_control_unavailable' if type(error).__name__ == 'TakeControlTimeoutError' else
                prefix + '_rejected' if code == 424 else
                prefix + '_outcome_unknown' if receipt['command_sent'] else
                'desk_connection_or_status_failed')
        return receipt


def unlock_joints(address, *, control=None):
    receipt = dict(ok=False, operation='unlock_joints', brake_state='unknown',
                   command_sent=False, synthetic=False, physical_evidence=False,
                   control_retained=False)
    username = os.environ.get('FRANKA_DESK_USERNAME', '')
    password = os.environ.get('FRANKA_DESK_PASSWORD', '')
    if not username or not password:
        return dict(receipt, error='desk_credentials_missing')
    persistent = control is not None
    owner = control if persistent else DeskControl(address)
    try:
        import franky
        owner.require_page()
        desk = owner.connection(username, password)
        before = desk.brake_state
        receipt['brake_state'] = before.value
        if before != franky.BrakeState.UNLOCKED:
            # A retained token is checked on the device; never assume username
            # alone confers ownership. The library handles its own token validity.
            if not desk.has_control:
                owner.request_control(desk)
            owner.require_page()
            receipt['command_sent'] = True
            desk.unlock_brakes()
            deadline = time.monotonic() + 10
            while True:
                state = desk.brake_state
                receipt['brake_state'] = state.value
                if state == franky.BrakeState.UNLOCKED:
                    break
                if time.monotonic() >= deadline:
                    receipt['error'] = 'desk_unlock_not_confirmed'
                    return receipt
                time.sleep(.2)
        receipt.update(ok=True, physical_evidence=True,
                       already_unlocked=before == franky.BrakeState.UNLOCKED,
                       control_retained=persistent and bool(desk.has_control))
    except Exception as error:
        code = getattr(error, 'http_code', None)
        receipt['rejection_details'] = rejection_details(error)
        if str(error)=='live_control_page_required': reason='live_control_page_required'
        elif code in (401, 403): reason = 'desk_authentication_failed'
        elif type(error).__name__ == 'TakeControlTimeoutError': reason = 'desk_control_unavailable'
        elif receipt['command_sent']: reason = 'desk_unlock_outcome_unknown'
        else: reason = 'desk_connection_or_status_failed'
        receipt['error'] = reason
    finally:
        # Retain the same session even after a rejected request. Never retry an
        # unlock; disconnect/credential changes/explicit release drop ownership.
        if not persistent:
            if not owner.close()['ok']:
                receipt['cleanup_warning'] = 'desk_control_release_failed'
    return receipt
