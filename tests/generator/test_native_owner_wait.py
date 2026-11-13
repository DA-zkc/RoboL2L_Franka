import fcntl
import tempfile
import threading
import time
import unittest
from pathlib import Path

from task_generator.native_verifier import acquire_native_owner


class NativeOwnerWaitTests(unittest.TestCase):
    def test_active_owner_waits_with_heartbeat_then_acquires(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'owner.lock'
            beats = []
            with path.open('a') as first, path.open('a') as second:
                fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
                def release():
                    time.sleep(.03)
                    fcntl.flock(first, fcntl.LOCK_UN)
                thread = threading.Thread(target=release)
                thread.start()
                acquire_native_owner(second, lambda: beats.append(True), poll_seconds=.005)
                thread.join()
                self.assertTrue(beats)
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_cancelled_heartbeat_does_not_take_ownership(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'owner.lock'
            with path.open('a') as first, path.open('a') as second:
                fcntl.flock(first, fcntl.LOCK_EX | fcntl.LOCK_NB)
                def cancelled():
                    raise RuntimeError('lease cancelled')
                with self.assertRaisesRegex(RuntimeError, 'lease cancelled'):
                    acquire_native_owner(second, cancelled, poll_seconds=.005)
