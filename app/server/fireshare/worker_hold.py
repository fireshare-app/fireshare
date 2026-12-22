"""Putting off a web worker's recycle while one of its threads has long work to finish.

gunicorn restarts each worker after max_requests requests (gunicorn.conf.py), and a
restart ends the worker's threads with it. A render (api/editor.py) runs in a thread
of the worker that queued it, for minutes or hours, while the editor and the renders
tray ask that same server about it every second or two: those requests alone would
bring the worker to its limit, and the render would be killed part-way.

While a hold is open the worker has no request limit. When the last one closes its
limit is back; a worker already past it restarts after its next request, as it would
have, with nothing left running in it.

gunicorn.conf.py hands the worker over when it starts (post_worker_init). Anywhere
else (the CLI, the tests, the dev server) there is no worker, and a hold does nothing.
"""
import sys
import threading
from contextlib import contextmanager

_lock = threading.Lock()
_worker = None
_holds = 0
_limit = None


def attach(worker):
    """Called once in each gunicorn worker, with the worker."""
    global _worker
    with _lock:
        _worker = worker


@contextmanager
def hold():
    """For the block: this worker is not restarted for having served max_requests."""
    global _holds, _limit
    with _lock:
        if _worker is not None:
            if _holds == 0:
                # The worker compares its request count with this on every request.
                _limit = _worker.max_requests
                _worker.max_requests = sys.maxsize
            _holds += 1
    try:
        yield
    finally:
        with _lock:
            if _worker is not None:
                _holds -= 1
                if _holds == 0:
                    _worker.max_requests = _limit
                    _limit = None


def held(target):
    """`target`, run inside a hold: for a thread's target."""
    def run(*args, **kwargs):
        with hold():
            return target(*args, **kwargs)
    return run


def holding():
    """How many holds are open in this worker."""
    return _holds
