"""Exclude explicit calibration operations and a standalone return on the same FR3 station."""
from contextlib import contextmanager
import fcntl
import os
import stat


@contextmanager
def calibration_or_return():
    path = f'/tmp/robol2l-fr3-calibration-{os.getuid()}.lock'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or not stat.S_ISREG(info.st_mode):
            raise ValueError('Calibration interlock unavailable. Inspect the station before retrying.')
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Station busy. Wait for the current capture, solve or reset to finish.') from None
        yield
    finally:
        os.close(fd)
