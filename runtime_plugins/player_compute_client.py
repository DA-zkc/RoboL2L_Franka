"""Transparent cap-harness launcher; only phase simulation calls use transport."""
from __future__ import annotations

import json
import os
import signal
import threading
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener
import uuid

TRANSPORT_ENV = 'TG_PLAYER_HARNESS_TRANSPORT'


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    transport = os.environ.get(TRANSPORT_ENV)
    if not transport or not argv or argv[0] not in ('run', 'run-batch'):
        from cap_harness.cli import main as native_main
        previous = sys.argv
        try:
            sys.argv = [previous[0],*argv]
            return native_main()
        finally:
            sys.argv = previous
    job_id = None
    submitted = False
    previous_signals = {}
    cancelled = False
    def on_signal(signum, frame):
        nonlocal cancelled
        cancelled = True
    if threading.current_thread() is threading.main_thread():
        for signum in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
            previous_signals[signum] = signal.signal(signum,on_signal)
    try:
        binding = json.loads(transport)
        if set(binding) != {'url','token'} or not isinstance(binding['token'],str):
            raise ValueError('invalid compute transport')
        url = urlsplit(binding['url'])
        if (url.scheme != 'http' or url.hostname != '127.0.0.1' or not url.port or
                url.username or url.password or url.path != '/v1/jobs' or url.query or url.fragment):
            raise ValueError('compute transport must use its assigned localhost endpoint')
        # Ignore proxy environment settings; the token must remain on loopback.
        opener = build_opener(ProxyHandler({}))
        job_id = uuid.uuid4().hex
        def request(payload):
            raw = json.dumps(payload,sort_keys=True,separators=(',',':')).encode()
            req = Request(binding['url'],data=raw,headers={
                'Content-Type':'application/json','Authorization':'Bearer '+binding['token']},method='POST')
            # A dropped submit response is retried with EXACTLY the same ID.
            attempt = 0
            while True:
                try:
                    with opener.open(req,timeout=10) as response:
                        raw = response.read(2*1024*1024+1)
                    if len(raw) > 2*1024*1024:
                        raise ValueError('compute response exceeds bound')
                    return json.loads(raw)
                except HTTPError:
                    raise ValueError('compute request refused') from None
                except (URLError,TimeoutError,ConnectionError,OSError):
                    if attempt >= 4 and payload.get('cancel') is not True:
                        raise ValueError('compute transport unavailable; submission '+job_id+' must be reconciled') from None
                    # A cancellation cannot be acknowledged locally while an
                    # unknown simulator might still be alive on the broker.
                    time.sleep(min(.2*2**min(attempt,4),2))
                    attempt += 1
        submitted = True
        result = request({'id':job_id,'argv':argv})
        while result.get('state') in ('pending','running'):
            if cancelled:
                result = request({'id':job_id,'cancel':True})
            else:
                time.sleep(.25)
                result = request({'id':job_id})
        if result.get('id') != job_id or result.get('state') not in ('completed','failed','cancelled'):
            raise ValueError('unresolved compute submission '+job_id)
        sys.stdout.write(result.get('stdout','')); sys.stdout.flush()
        code = result.get('returncode')
        return code if not cancelled and type(code) is int and 0 <= code <= 255 else 1
    except (ValueError,TypeError,KeyError):
        if submitted:
            try:
                request({'id':job_id,'cancel':True})
            except (ValueError,TypeError,KeyError):
                # Refusal means this ID was never admitted (for example an
                # invalid token or invalid argv); no backend can be cancelled.
                pass
        print('cap-harness: phase compute transport failed; inspect the private host audit',file=sys.stderr)
        return 1
    finally:
        for signum,handler in previous_signals.items():
            signal.signal(signum,handler)


if __name__ == '__main__':
    raise SystemExit(main())
