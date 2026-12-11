"""Write lock: vor-mcp is the only writer, and write actions happen one after another.

Even when Telegram, the phone and the sleep phase are active at the same time. Every session starts its own
vor-mcp process (stdio); the lock is a `flock` on a file, so it works across processes and
disappears by itself when a process dies.
"""

from __future__ import annotations

import fcntl
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DEFAULT_TIMEOUT_S = 120.0

# Whoever already holds the lock (within this thread) may take it again, for example `remember` calling `search`
# internally. Without this a second `flock` on a new file handle blocks itself.
_fixed = threading.local()


class SlotTimeout(TimeoutError):
    """The write lock stayed busy for too long."""


@contextmanager
def write_lock(vor_map: Path, timeout_s: float | None = DEFAULT_TIMEOUT_S):
    """Take the write lock. `timeout_s=None` waits indefinitely."""
    vor_map.mkdir(parents=True, exist_ok=True)
    file = vor_map / "write.lock"
    # After a fork the child process inherits this bookkeeping but not the lock itself: start over.
    depth = getattr(_fixed, "depth", None)
    if depth is None or getattr(_fixed, "pid", None) != os.getpid():
        depth = _fixed.depth = {}
        _fixed.pid = os.getpid()
    key = str(file.resolve())
    if depth.get(key):
        depth[key] += 1
        try:
            yield
        finally:
            depth[key] -= 1
        return
    with open(file, "w") as grip:
        if timeout_s is None:
            fcntl.flock(grip, fcntl.LOCK_EX)
        else:
            ending = time.monotonic() + timeout_s
            while True:
                try:
                    fcntl.flock(grip, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= ending:
                        raise SlotTimeout(f"the write lock was still busy after {timeout_s:g} s") from None
                    time.sleep(0.05)
        depth[key] = 1
        try:
            yield
        finally:
            depth[key] = 0
            fcntl.flock(grip, fcntl.LOCK_UN)
