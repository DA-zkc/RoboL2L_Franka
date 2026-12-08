"""Live document leases and single-use handoffs across a tab reload."""
import threading
import time
from uuid import uuid4


class PanelPresence:
    def __init__(self, clock=time.monotonic, ttl=75, reload_window=8):
        self.clock, self.ttl, self.reload_window = clock, ttl, reload_window
        self.lock = threading.Lock()
        self.pages = {}  # document key -> heartbeat deadline
        self.tickets = {}  # document key -> single-use handoff ticket
        # Only live documents may retrieve a lost registration reply. Looking
        # up the same registration never renews its heartbeat.
        self.registrations = {}
        self.detached = {}  # ticket -> (revoked page key, deadline, reason)
        self.cleanup_reason = None
        self.cleanup_pending = False

    def _empty(self, reason):
        if not self.pages and not self.detached:
            self.cleanup_pending = True
            self.cleanup_reason = reason

    def _expire(self):
        now = self.clock()
        for key, deadline in list(self.pages.items()):
            if deadline <= now:
                self._drop(key, 'heartbeat_expired')
        for ticket, (_, deadline, reason) in list(self.detached.items()):
            if deadline <= now:
                del self.detached[ticket]
                self._empty(reason)

    def _drop(self, key, reason):
        live_until = self.pages.pop(key, None)
        now = self.clock()
        if live_until is None:
            # TCP teardown can beat pagehide. An explicit close then shortens
            # the reservation, but late events can never extend or steal it.
            if reason == 'page_closed':
                for ticket, (old, limit, why) in self.detached.items():
                    if old == key:
                        self.detached[ticket] = (old, min(limit, now+self.reload_window), reason)
                        break
            return
        ticket = self.tickets.pop(key, None)
        self.registrations.pop(key, None)
        if ticket and reason != 'heartbeat_expired':
            limit = now+self.reload_window
            if reason == 'stream_lost':
                # A transport interruption is not proof the tab was closed.
                # Honour only this tab's ticket, within its last heartbeat TTL.
                limit = live_until
            self.detached[ticket] = (key, limit, reason)
        self._empty(reason)

    def disconnected(self, key):
        """Internal stream teardown. No key from this document may authorize a write."""
        with self.lock:
            self._expire()
            self._drop(key, 'stream_lost')

    def update(self, action, key=None, request_id=None):
        with self.lock:
            self._expire()
            # Network close and pagehide can arrive twice or after a replacement opens.
            if action == 'close':
                self._drop(key, 'page_closed')
                return {}
            if self.cleanup_pending:
                raise ValueError('panel_release_pending')
            registration = (action, key, request_id) if request_id is not None else None
            if registration:
                if (action not in ('attach','resume') or not isinstance(request_id,str) or
                        len(request_id)!=32 or any(c not in '0123456789abcdef' for c in request_id)):
                    raise ValueError('invalid_page_request')
                for live, record in self.registrations.items():
                    if record == registration:
                        return {'page':live,'handoff':self.tickets[live]}
            if action == 'resume':
                if key in self.detached:
                    del self.detached[key]
                else:
                    previous = next((p for p, ticket in self.tickets.items() if ticket == key), None)
                    if previous is None:
                        raise ValueError('panel_handoff_expired')
                    # Reload may arrive before the old stream disconnects.
                    del self.tickets[previous]
                    del self.pages[previous]
                    self.registrations.pop(previous, None)
                action = 'attach'
            elif action in ('attach', 'open') and not self.pages and self.detached:
                # An unrelated tab may not inherit a closed tab's Desk control.
                raise ValueError('panel_release_pending')
            if action in ('open', 'attach'):
                key = uuid4().hex
            elif action != 'pulse' or key not in self.pages:
                raise ValueError('panel_lease_expired')
            self.pages[key] = self.clock() + self.ttl
            if action == 'attach':
                self.tickets[key] = uuid4().hex
                if registration:
                    self.registrations[key] = registration
                return {'page': key, 'handoff': self.tickets[key]}
            return {'page': key}

    def present(self):
        with self.lock:
            self._expire()
            return bool(self.pages)

    def contains(self, key):
        with self.lock:
            self._expire()
            return key in self.pages

    def cleaned(self):
        with self.lock:
            self.cleanup_pending = False
            self.cleanup_reason = None
