"""Cancel host-side model waiting without applying a detached late response."""
from copy import deepcopy
import queue
import threading


class ModelWaitCancelled(RuntimeError):
    def __init__(self):
        super().__init__('model_wait_cancelled')


# Shared by the experiment and CaP panels. A slot belongs to the transport until
# it really returns, even when its host has stopped waiting. No unbounded threads.
_pending = threading.BoundedSemaphore(2)


def cancellable_decision(model, messages, cancel):
    if cancel():
        raise ModelWaitCancelled()
    slots = _pending
    if not slots.acquire(blocking=False):
        raise RuntimeError('model_requests_still_finishing')
    # Keep the official CLI joined until its complete process group is stopped.
    if callable(getattr(type(model), 'decide_cancellable', None)):
        try:
            try:
                value = model.decide_cancellable(deepcopy(messages), cancel)
            except Exception:
                if cancel(): raise ModelWaitCancelled() from None
                raise
            if cancel(): raise ModelWaitCancelled()
            return value
        finally:
            slots.release()
    result = queue.Queue(maxsize=1)
    try:
        request = deepcopy(messages)
        if cancel():
            raise ModelWaitCancelled()
        def work():
            try:
                result.put((True, model.decide(request)))
            except BaseException as error:
                result.put((False, error))
            finally:
                slots.release()
        threading.Thread(target=work, daemon=True, name='model-request').start()
    except BaseException:
        slots.release()
        raise
    while True:
        if cancel():
            raise ModelWaitCancelled()
        try:
            ok, value = result.get(timeout=.05)
        except queue.Empty:
            continue
        if cancel():
            raise ModelWaitCancelled()
        if not ok:
            raise value
        return value
