"""Process-local browser leases. Closing or expiring a lease cannot renew it."""
import threading
import time
from uuid import uuid4


class PanelPresence:
    def __init__(self, clock=time.monotonic, ttl=75):
        self.clock, self.ttl = clock, ttl
        self.lock = threading.Lock()
        self.pages = {}
        self.cleanup_pending = False

    def _expire(self):
        for key, deadline in list(self.pages.items()):
            if deadline <= self.clock():
                self._drop(key)

    def _drop(self, key):
        if self.pages.pop(key, None) is not None and not self.pages:
            self.cleanup_pending = True

    def update(self, action, key=None):
        with self.lock:
            self._expire()
            if action == 'close':
                self._drop(key)
                return {}
            if self.cleanup_pending:
                raise ValueError('panel_release_pending')
            if action == 'open':
                key = uuid4().hex
            elif action != 'pulse' or key not in self.pages:
                raise ValueError('panel_lease_expired')
            self.pages[key] = self.clock() + self.ttl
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
