"""Graceful process signals: retain a live service when cleanup is unconfirmed."""
import signal
import threading


def install_shutdown_handlers(server, cleanup):
    previous = {}
    lock = threading.Lock()

    def shutdown():
        try:
            cleanup()
            server.shutdown()
        except Exception:
            # Never print arbitrary device exceptions (they may contain credentials).
            print('Shutdown not completed: device cleanup unconfirmed; service retained for retry.', flush=True)
        finally:
            lock.release()

    def request_shutdown(signum, frame):
        if lock.acquire(blocking=False):
            threading.Thread(target=shutdown, name='graceful-shutdown', daemon=True).start()

    names = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, 'SIGHUP'):
        names.append(signal.SIGHUP)
    for name in names:
        previous[name] = signal.signal(name, request_shutdown)

    def restore():
        for name, handler in previous.items():
            signal.signal(name, handler)
    return restore
