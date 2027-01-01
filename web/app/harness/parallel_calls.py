"""Independent model questions of one run, asked at the same time."""
import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor

WORKERS = 6


def ordered(function, items, workers=WORKERS):
    """Yield ``function(item)`` for each item in order, running several at once.

    After a failure no further item starts; those already running finish, so their answers and
    charges are recorded. The failure is raised when its turn comes."""
    items = list(items)
    if len(items) < 2:
        yield from map(function, items)
        return
    stopped = threading.Event()

    def one(item):
        if stopped.is_set():
            return None
        try:
            return function(item)
        except BaseException:
            stopped.set()
            raise
    with ThreadPoolExecutor(min(workers, len(items))) as pool:
        # Each item sees the caller's context (application, settings). They start in order, so a
        # failure is always found before any item that was skipped because of it.
        futures = [pool.submit(contextvars.copy_context().run, one, item) for item in items]
        try:
            for future in futures:
                yield future.result()
        finally:
            stopped.set()
