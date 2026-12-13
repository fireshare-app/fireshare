"""Uploads in the moment between landing in the library and being scanned.

An uploaded video takes its media name first and gets its database row a
moment later, from the scan-video run the upload launches. A scheduled scan
that walks the library in between used to index the file itself, as a plain
library file. Everything the upload asked for was then lost: the uploader,
title, tags, game, the collection and the private flag that keeps a video
meant for a private collection out of the public feeds.

So an upload claims its path before the file appears there, scan_videos leaves
claimed paths to the upload's own scan, and that scan releases the claim when
it ends. A claim is a file in shared memory, named for the path, the way
claim_sentinel's are, so gunicorn workers and the CLI processes they launch all
see it and a restart clears it. A claim older than CLAIM_TTL is ignored, so a
file whose scan never ran is still indexed by a later scheduled scan.
"""
import hashlib
import os
import tempfile
import time

from . import logger

CLAIM_TTL = 30 * 60  # seconds


def _claim_dir():
    return "/dev/shm" if os.path.isdir("/dev/shm") else tempfile.gettempdir()


def _claim_file(path):
    key = hashlib.sha256(os.path.abspath(str(path)).encode()).hexdigest()[:32]
    return os.path.join(_claim_dir(), f"fireshare_upload_{key}")


def claim(path):
    """Mark path as an upload that its own scan-video will index."""
    try:
        with open(_claim_file(path), 'w') as f:
            f.write(os.path.abspath(str(path)))
    except OSError as e:
        logger.warning(f"Could not claim upload path {path}: {e}")


def release(path):
    try:
        os.remove(_claim_file(path))
    except FileNotFoundError:
        pass
    except OSError as e:
        logger.warning(f"Could not release upload path {path}: {e}")


def is_claimed(path):
    try:
        age = time.time() - os.path.getmtime(_claim_file(path))
    except OSError:
        return False
    return age < CLAIM_TTL
