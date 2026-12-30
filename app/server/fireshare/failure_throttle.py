"""Counting failed guesses, for the throttles in front of passwords and tokens.

The failures are kept in a small SQLite file in shared memory, so every gunicorn
worker counts against the same limits and a worker that restarts (max_requests)
forgets nothing. gunicorn.conf.py's on_starting removes the files with the other
fireshare_* ones, so restarting the server clears the counts, which an attacker
cannot force. If the file cannot be used, a process counts in its own memory
instead: weaker, but never no limit at all.

Each throttle has a file of its own, so failures of one kind never count towards,
clear or push out those of another.
"""
import hashlib
import os
import sqlite3
import tempfile
import threading
import time
from contextlib import closing

from . import logger

WINDOW_SECONDS = 300

# Bounds the space an attacker rotating source addresses can cause a throttle to
# hold. Entries older than the window are dropped first, so this only bites under an
# active distributed attempt.
_MAX_TRACKED_KEYS = 4096

# How long to wait for another worker's write, each of which takes a moment.
_BUSY_SECONDS = 5


def _store_dir():
    return "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()


def _digest(key):
    """The key as stored: the same small size whatever a caller sent as part of it."""
    return hashlib.sha256(key.encode('utf-8', 'surrogatepass')).hexdigest()


def _prepare(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS failures (key TEXT NOT NULL, at REAL NOT NULL)')
    conn.execute('CREATE INDEX IF NOT EXISTS failures_key_at ON failures (key, at)')
    return conn


class FailureThrottle:
    """Failures per key over the last `window` seconds. The callers pass `limits`, the
    (key, most failures allowed) pairs that apply to one attempt."""

    def __init__(self, name, window=WINDOW_SECONDS):
        self.name = name
        self.window = window
        self._lock = threading.Lock()
        self._memory = None  # this process's own counts, once the shared file has failed

    def retry_after(self, limits):
        """Seconds the caller must wait, or 0 when the attempt may proceed."""
        now = time.time()

        def work(conn):
            wait = 0
            for key, limit in limits:
                count, oldest = conn.execute(
                    'SELECT COUNT(*), MIN(at) FROM failures WHERE key = ? AND at > ?',
                    (_digest(key), now - self.window)).fetchone()
                if count >= limit:
                    wait = max(wait, int(oldest + self.window - now) + 1)
            return wait

        return self._run(work)

    def record_failure(self, limits):
        now = time.time()

        def work(conn):
            conn.execute('DELETE FROM failures WHERE at <= ?', (now - self.window,))
            for key, limit in limits:
                key = _digest(key)
                conn.execute('INSERT INTO failures (key, at) VALUES (?, ?)', (key, now))
                # A blocked caller that keeps hammering should not grow this without
                # bound; everything past the limit tells us nothing extra.
                conn.execute('DELETE FROM failures WHERE key = ? AND rowid NOT IN '
                             '(SELECT rowid FROM failures WHERE key = ? ORDER BY at DESC, rowid DESC LIMIT ?)',
                             (key, key, limit))
            tracked = conn.execute('SELECT COUNT(DISTINCT key) FROM failures').fetchone()[0]
            if tracked > _MAX_TRACKED_KEYS:
                # Keep the most recently active keys; an attacker churning through source
                # addresses should not be able to push a real offender's counter out.
                conn.execute('DELETE FROM failures WHERE key IN '
                             '(SELECT key FROM failures GROUP BY key ORDER BY MAX(at) LIMIT ?)',
                             (tracked - _MAX_TRACKED_KEYS,))

        self._run(work, write=True)

    def clear(self, limits):
        """Forget the failures for these keys after a success."""
        keys = [(_digest(key),) for key, _ in limits]
        # Usually there are none, and looking takes no lock from the other workers.
        if self._run(lambda conn: any(
                conn.execute('SELECT 1 FROM failures WHERE key = ? LIMIT 1', key).fetchone() for key in keys)):
            self._run(lambda conn: conn.executemany('DELETE FROM failures WHERE key = ?', keys), write=True)

    def _open_shared(self):
        path = os.path.join(_store_dir(), f'fireshare_throttle_{self.name}.sqlite')
        # Created here because SQLite would make it readable by every user.
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
        # Autocommit: the transactions are the explicit ones below.
        return sqlite3.connect(path, timeout=_BUSY_SECONDS, isolation_level=None)

    def _run(self, work, write=False):
        """work(conn) on the shared counts, or on this process's own if those fail. A
        write holds the file's lock from the start, so no other worker's comes between
        what it reads and what it writes."""
        with self._lock:
            if self._memory is None:
                try:
                    # Opened for each call: a connection must not cross a fork.
                    with closing(self._open_shared()) as conn:
                        _prepare(conn)
                        if not write:
                            return work(conn)
                        conn.execute('BEGIN IMMEDIATE')
                        result = work(conn)
                        conn.execute('COMMIT')
                        return result
                except (OSError, sqlite3.Error) as e:
                    logger.warning(f"Could not use the shared {self.name} throttle, so this process "
                                   f"counts failures on its own: {e}")
                    self._memory = _prepare(sqlite3.connect(':memory:', isolation_level=None,
                                                            check_same_thread=False))
            return work(self._memory)
